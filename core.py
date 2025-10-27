import os
import re
import json
import zlib
import difflib
import logging
import requests
import vdf
from pathlib import Path

logger = logging.getLogger("core_utils")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logger.addHandler(ch)

# ----------------------
# Files (config & overrides)
# ----------------------
PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
OVERRIDES_PATH = PROJECT_ROOT / "overrides.json"

DEFAULT_CONFIG = {
    "steam_user_data_path": r"C:\Program Files (x86)\Steam\userdata\97930706\config",
    "grid_folder": "",   # if empty will derive from steam_user_data_path/grid
    "steamgriddb_api_key": "",
    "game_folders": []
}


def load_config():
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            # ensure keys
            for k, v in DEFAULT_CONFIG.items():
                cfg.setdefault(k, v)
            # derive grid_folder if empty
            if not cfg.get("grid_folder") and cfg.get("steam_user_data_path"):
                cfg["grid_folder"] = os.path.join(cfg["steam_user_data_path"], "grid")
            return cfg
        except Exception as e:
            logger.warning(f"Failed to read config.json: {e}")
            return DEFAULT_CONFIG.copy()
    else:
        cfg = DEFAULT_CONFIG.copy()
        if cfg.get("steam_user_data_path"):
            cfg["grid_folder"] = os.path.join(cfg["steam_user_data_path"], "grid")
        save_config(cfg)
        return cfg


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        logger.info(f"Saved config to {CONFIG_PATH}")
        return True
    except Exception as e:
        logger.error(f"Failed to save config.json: {e}")
        return False


def load_overrides():
    if OVERRIDES_PATH.exists():
        try:
            with open(OVERRIDES_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to read overrides.json: {e}")
            return {}
    return {}


def save_overrides(overrides: dict):
    try:
        with open(OVERRIDES_PATH, "w", encoding="utf-8") as f:
            json.dump(overrides, f, indent=2)
        logger.info(f"Saved overrides to {OVERRIDES_PATH}")
        return True
    except Exception as e:
        logger.error(f"Failed to save overrides.json: {e}")
        return False


# ----------------------
# Helpers: filesystem scanning & exe detection
# ----------------------
def read_games_from_paths(paths):
    """
    Given a list of paths, return a list of absolute game-folder paths.

    If a path contains .exe files itself (direct game folder), include it.
    Otherwise treat as collection and include immediate child directories.
    """
    result = []
    for p in paths:
        if not p:
            continue
        p = os.path.abspath(p)
        if not os.path.exists(p):
            logger.warning(f"Configured path doesn't exist: {p}")
            continue

        # If path looks like a direct game folder (contains exe)
        try:
            if any(f.lower().endswith(".exe") for f in os.listdir(p) if os.path.isfile(os.path.join(p, f))):
                result.append(p)
                continue
        except Exception:
            continue

        # Otherwise take immediate child directories
        try:
            for child in os.listdir(p):
                child_abs = os.path.join(p, child)
                if os.path.isdir(child_abs):
                    result.append(child_abs)
        except Exception:
            continue
    # unique & sorted
    return sorted(list(dict.fromkeys(result)))


def generate_appid(game_name, exe_path):
    unique_name = (exe_path or "" + game_name).encode("utf-8")
    return str(zlib.crc32(unique_name) | 0x80000000)


def find_main_exe(game_dir, override_filename="main_exe.txt"):
    """
    Intelligent executable detection with manual override.

    Returns absolute path to candidate exe or None.
    """
    game_dir = os.path.abspath(game_dir)
    # manual override file
    override_file = os.path.join(game_dir, override_filename)
    if os.path.exists(override_file):
        try:
            with open(override_file, "r", encoding="utf-8") as f:
                candidate = f.read().strip()
            if candidate:
                if os.path.isabs(candidate):
                    if os.path.exists(candidate):
                        return os.path.abspath(candidate)
                else:
                    candidate_path = os.path.join(game_dir, candidate)
                    if os.path.exists(candidate_path):
                        return os.path.abspath(candidate_path)
        except Exception as e:
            logger.warning(f"Reading override file failed: {e}")

    blacklist = [
        "unins", "uninstall", "setup", "installer", "crash", "report",
        "config", "helper", "updater", "vcredist", "vc_redist", "readme",
        "discord", "steam", "uninstall", "uninstaller"
    ]
    folder_name = os.path.basename(game_dir).lower()
    candidates = []

    for root, _, files in os.walk(game_dir):
        for file in files:
            if not file.lower().endswith(".exe"):
                continue
            file_lower = file.lower()
            full_path = os.path.join(root, file)
            try:
                size = os.path.getsize(full_path)
            except Exception:
                size = 0

            penalty = -100 if any(b in file_lower for b in blacklist) else 0
            score = 0 + penalty
            if folder_name and folder_name in file_lower:
                score += 30
            if "game" in file_lower:
                score += 10
            if "launch" in file_lower and penalty == 0:
                score += 5
            if file_lower.count("_") < 2 and file_lower.count("-") < 2:
                score += 2
            score += min(size / 40_000_000.0, 15)
            try:
                rel = Path(full_path).relative_to(game_dir)
                depth = len(rel.parts) - 1
            except Exception:
                depth = 0
            score -= depth * 2

            candidates.append((score, size, full_path))

    if not candidates:
        return None

    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    best = candidates[0]
    logger.debug(f"Chosen exe for {game_dir}: {best[2]} (score={best[0]:.1f})")
    return os.path.abspath(best[2])


# ----------------------
# Name inference & search variants
# ----------------------
def infer_game_name(folder_name):
    clean = re.sub(r"^[\[\(].*?[\]\)]\s*", "", folder_name)
    clean = re.sub(r"v?\d+(\.\d+)*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"[_\-]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean)
    clean = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", clean)
    clean = re.sub(r"(setup|installer|edition|collection|repack|legacy|game|release|remastered|complete)$",
                   "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean.title()


def generate_name_variations(base_name):
    name = infer_game_name(base_name)
    variations = {name, name.lower(), name.title()}
    if name.lower().startswith("the "):
        variations.add(name[4:])
    variations.add(re.sub(r"([A-Za-z])([0-9])", r"\1 \2", name))
    spaced = re.sub(r"(?<!\s)([A-Z])", r" \1", name)
    variations.add(spaced)
    return [v.strip() for v in variations if v.strip()]


# ----------------------
# SteamGridDB interactions
# ----------------------
def _sgdb_get(endpoint, api_key):
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    url = f"https://www.steamgriddb.com/api/v2/{endpoint}"
    try:
        r = requests.get(url, headers=headers, timeout=15)
        if r.status_code != 200:
            logger.debug(f"sgdb {url} -> {r.status_code}")
            return None
        return r.json()
    except Exception as e:
        logger.warning(f"SteamGridDB request failed: {e}")
        return None


def find_best_match(game_name, api_key):
    for variant in generate_name_variations(game_name):
        endpoint = f"search/autocomplete/{variant}"
        data = _sgdb_get(endpoint, api_key)
        if not data or not data.get("success") or not data.get("data"):
            continue
        candidates = data["data"]
        for c in candidates:
            if c["name"].strip().lower() == variant.strip().lower():
                return c["id"]
        names = [c["name"] for c in candidates]
        best = difflib.get_close_matches(variant, names, n=1, cutoff=0.6)
        if best:
            match_name = best[0]
            for c in candidates:
                if c["name"] == match_name:
                    return c["id"]
    return None


def fetch_steamgriddb_image(game_id, image_type, api_key):
    """
    image_type: "grid", "hero", "wide", "logo"
    - grid -> /grids
    - hero/wide -> /heroes (we pick by aspect ratio)
    - logo -> /logos
    """
    type_map = {
        "grid": f"grids/game/{game_id}",
        "hero": f"heroes/game/{game_id}",
        "wide": f"heroes/game/{game_id}",
        "logo": f"logos/game/{game_id}",
    }
    endpoint = type_map.get(image_type)
    if not endpoint:
        return None
    data = _sgdb_get(endpoint, api_key)
    if not data or not data.get("success") or not data.get("data"):
        return None
    items = data["data"]

    # grid: prefer tall verticals
    if image_type == "grid":
        for it in items:
            w = it.get("width") or 0
            h = it.get("height") or 1
            if h > w:
                return it.get("url")
        return items[0].get("url")

    # logo: prefer small heights
    if image_type == "logo":
        for it in items:
            h = it.get("height") or 0
            if h <= 300:
                return it.get("url")
        return items[0].get("url")

    # hero/wide: choose by aspect ratio
    if image_type in ("hero", "wide"):
        wide_candidates = []
        hero_candidates = []
        for it in items:
            w = it.get("width") or 0
            h = it.get("height") or 1
            aspect = (w / h) if h else 0
            if aspect >= 1.8:
                wide_candidates.append((aspect, it))
            else:
                hero_candidates.append((abs(aspect - 1.5), it))
        if image_type == "wide":
            if wide_candidates:
                wide_candidates.sort(key=lambda x: (x[0], x[1].get("width", 0)), reverse=True)
                return wide_candidates[0][1].get("url")
            if hero_candidates:
                hero_candidates.sort(key=lambda x: (-x[1].get("width", 0)))
                return hero_candidates[0][1].get("url")
        else:  # hero
            if hero_candidates:
                hero_candidates.sort(key=lambda x: (x[0], -x[1].get("width", 0)))
                return hero_candidates[0][1].get("url")
            if wide_candidates:
                wide_candidates.sort(key=lambda x: (x[0], x[1].get("width", 0)))
                return wide_candidates[0][1].get("url")
    return items[0].get("url")


def download_image(url, dest):
    if not url:
        return False
    try:
        dest = os.path.abspath(dest)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest):
            return True
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            with open(dest, "wb") as f:
                f.write(r.content)
            return True
    except Exception as e:
        logger.warning(f"download_image failed: {e}")
    return False


# ----------------------
# Shortcuts VDF helpers (optional final write)
# ----------------------
def load_shortcuts_vdf(shortcuts_file):
    if os.path.exists(shortcuts_file):
        try:
            with open(shortcuts_file, "rb") as f:
                return vdf.binary_load(f)
        except Exception as e:
            logger.warning(f"load_shortcuts_vdf: {e}")
    return {"shortcuts": {}}


def write_shortcuts_vdf(shortcuts_file, shortcuts_dict):
    try:
        os.makedirs(os.path.dirname(shortcuts_file), exist_ok=True)
        with open(shortcuts_file, "wb") as f:
            vdf.binary_dump(shortcuts_dict, f)
        return True
    except Exception as e:
        logger.error(f"write_shortcuts_vdf: {e}")
        return False


# ----------------------
# High-level scanning + sync functions
# ----------------------
def scan_games(game_folders, api_key=None, fetch_images=False):
    """
    Scan the folders and return a list of game dicts:
    {
      "folder": folder name,
      "path": absolute path,
      "inferred_name": inferred name,
      "exe": detected exe path or override,
      "appid": generated,
      "steamgriddb_id": id or None,
      "grid_url": ...,
      "hero_url": ...,
      "logo_url": ...
    }
    """
    cfg = load_config()
    overrides = load_overrides()
    abs_paths = read_games_from_paths(game_folders or cfg.get("game_folders", []))
    games = []
    for path in abs_paths:
        folder = os.path.basename(path)
        inferred = infer_game_name(folder)
        override = overrides.get(path) or overrides.get(inferred) or {}
        exe = override.get("exe") or find_main_exe(path)
        appid = generate_appid(override.get("name") or inferred, exe or "")
        sg_id = None
        grid_url = hero_url = logo_url = None
        if api_key:
            try:
                sg_id = find_best_match(override.get("name") or inferred, api_key)
                if sg_id and fetch_images:
                    grid_url = fetch_steamgriddb_image(sg_id, "grid", api_key)
                    wide_url = fetch_steamgriddb_image(sg_id, "wide", api_key)
                    hero_url = wide_url or fetch_steamgriddb_image(sg_id, "hero", api_key)
                    logo_url = fetch_steamgriddb_image(sg_id, "logo", api_key)
            except Exception as e:
                logger.warning(f"scan_images failed for {inferred}: {e}")

        games.append({
            "folder": folder,
            "path": path,
            "inferred_name": inferred,
            "override_name": override.get("name"),
            "exe": exe,
            "appid": appid,
            "steamgriddb_id": sg_id,
            "grid_url": grid_url,
            "hero_url": hero_url,
            "logo_url": logo_url,
        })
    return games


def sync_and_update_shortcuts(game_folders, api_key, config_grid_folder=None, write_shortcuts=False):
    """
    Run the full sync process:
    - scan games, fetch images (download into grid folder)
    - optionally write shortcuts.vdf if write_shortcuts path provided (not done by default)
    Returns dict: { "games": [...], "downloaded": n, "errors": [..] }
    """
    result = {"games": [], "downloaded": 0, "errors": []}
    cfg = load_config()
    overrides = load_overrides()
    grid_folder = config_grid_folder or cfg.get("grid_folder") or os.path.join(cfg.get("steam_user_data_path", ""), "grid")
    os.makedirs(grid_folder, exist_ok=True)

    games = scan_games(game_folders, api_key, fetch_images=True)
    result["games"] = games

    for g in games:
        try:
            # download grid/hero/logo into grid_folder using appid-based filenames
            appid = g.get("appid")
            if g.get("grid_url"):
                ext = os.path.splitext(g["grid_url"])[1] or ".jpg"
                p = os.path.join(grid_folder, f"{appid}p{ext}")
                if download_image(g["grid_url"], p):
                    result["downloaded"] += 1
            if g.get("hero_url"):
                ext = os.path.splitext(g["hero_url"])[1] or ".jpg"
                p = os.path.join(grid_folder, f"{appid}_hero{ext}")
                if download_image(g["hero_url"], p):
                    result["downloaded"] += 1
            if g.get("logo_url"):
                ext = os.path.splitext(g["logo_url"])[1] or ".png"
                p = os.path.join(grid_folder, f"{appid}_logo{ext}")
                if download_image(g["logo_url"], p):
                    result["downloaded"] += 1
        except Exception as e:
            logger.warning(f"Failed to download images for {g.get('path')}: {e}")
            result["errors"].append(str(e))

    # Optionally create/append shortcuts.vdf entries (NOT enabled by default).
    if write_shortcuts:
        try:
            shortcuts_file = os.path.join(cfg.get("steam_user_data_path", ""), "shortcuts.vdf")
            shortcuts = load_shortcuts_vdf(shortcuts_file)
            for g in games:
                # don't duplicate: simple check by appnameLower vs existing
                existing_names = {s.get("appname", "").strip().lower() for s in shortcuts.get("shortcuts", {}).values()}
                name = g.get("override_name") or g.get("inferred_name")
                if name.strip().lower() in existing_names:
                    continue
                exe = g.get("exe") or ""
                new_entry = {
                    "appid": g.get("appid"),
                    "appname": name,
                    "exe": f'"{exe}"',
                    "StartDir": f'"{g.get("path")}"',
                    "LaunchOptions": "",
                    "IsHidden": 0,
                    "AllowDesktopConfig": 1,
                    "OpenVR": 0,
                    "Devkit": 0,
                    "DevkitGameID": "",
                    "LastPlayTime": 0,
                    "tags": {}
                }
                shortcuts["shortcuts"][str(len(shortcuts["shortcuts"]))] = new_entry
            write_shortcuts_vdf(shortcuts_file, shortcuts)
        except Exception as e:
            logger.warning(f"Failed to write shortcuts.vdf: {e}")
            result["errors"].append(str(e))

    return result
