import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps  # Import ImageOps
import threading
import requests
import io
import os
import json

# Assuming your backend is in a file named 'core.py' in the same directory
from core import (
    load_config, save_config, load_overrides, save_overrides,
    scan_games, sync_and_update_shortcuts
)

# Use a standard 2:3 aspect ratio for grids
THUMB_SIZE = (100, 150)
GAMES_CACHE_PATH = "games_cache.json"  # <-- Cache file path

# ----------------------
# Cache Helper Functions
# ----------------------

def load_games_cache():
    """Loads the cached game list from games_cache.json"""
    if not os.path.exists(GAMES_CACHE_PATH):
        return []
    try:
        with open(GAMES_CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading games cache: {e}")
        return []

def save_games_cache(games_list):
    """Saves the game list to games_cache.json, stripping tk widgets."""
    clean_games = []
    # We only want to save the raw data, not the tk.StringVar objects
    data_keys = [
        "folder", "path", "inferred_name", "override_name", "exe",
        "appid", "steamgriddb_id", "grid_url", "hero_url", "logo_url"
    ]
    for g in games_list:
        clean_g = {key: g.get(key) for key in data_keys}
        clean_games.append(clean_g)

    try:
        with open(GAMES_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(clean_games, f, indent=2)
    except Exception as e:
        print(f"Error saving games cache: {e}")

def clear_games_cache():
    """Deletes the games_cache.json file."""
    try:
        if os.path.exists(GAMES_CACHE_PATH):
            os.remove(GAMES_CACHE_PATH)
        return True
    except Exception as e:
        print(f"Error clearing games cache: {e}")
        return False

# ----------------------
# Main Application Class
# ----------------------

class SteamGridManager(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SteamGridDB Manager")
        self.geometry("1200x750")
        self.config_data = load_config()
        self.overrides = load_overrides()
        
        # Load games from cache on startup
        self.games = load_games_cache()
        self.thumbnails = {} # This will store PhotoImage objects to prevent garbage collection

        self.create_tabs()
        self.load_config_tab()
        self.load_overrides_tab()
        self.load_games_tab()
        self.load_logs_tab()
        
        # Populate the list if we loaded games from cache
        if self.games:
            self.log(f"Loaded {len(self.games)} games from cache.")
            self.populate_game_list()
        else:
            self.log("App initialized. No cached games found.")

    # ---------------- Tabs ----------------
    def create_tabs(self):
        self.tabs = ttk.Notebook(self)
        self.tab_config = ttk.Frame(self.tabs, padding=10)
        self.tab_overrides = ttk.Frame(self.tabs, padding=10)
        self.tab_games = ttk.Frame(self.tabs, padding=10)
        self.tab_logs = ttk.Frame(self.tabs, padding=10)

        self.tabs.add(self.tab_config, text="Config")
        self.tabs.add(self.tab_overrides, text="Overrides")
        self.tabs.add(self.tab_games, text="Games")
        self.tabs.add(self.tab_logs, text="Logs")
        self.tabs.pack(fill="both", expand=True, padx=5, pady=5)

    # ---------------- Config Tab ----------------
    def load_config_tab(self):
        frame = self.tab_config
        pad = 5
        
        # --- Make column 1 expandable ---
        frame.grid_columnconfigure(1, weight=1)

        tk.Label(frame, text="Steam User Data Path:").grid(row=0, column=0, sticky="w", padx=pad, pady=pad)
        self.steam_path_var = tk.StringVar(value=self.config_data.get("steam_user_data_path", ""))
        tk.Entry(frame, textvariable=self.steam_path_var).grid(row=0, column=1, padx=pad, pady=pad, sticky="ew")
        tk.Button(frame, text="Browse...", command=self.browse_steam_path).grid(row=0, column=2, padx=pad, pady=pad)

        tk.Label(frame, text="Grid Folder:").grid(row=1, column=0, sticky="w", padx=pad, pady=pad)
        self.grid_folder_var = tk.StringVar(value=self.config_data.get("grid_folder", ""))
        tk.Entry(frame, textvariable=self.grid_folder_var).grid(row=1, column=1, padx=pad, pady=pad, sticky="ew")
        tk.Button(frame, text="Browse...", command=self.browse_grid_folder).grid(row=1, column=2, padx=pad, pady=pad)

        tk.Label(frame, text="SteamGridDB API Key:").grid(row=2, column=0, sticky="w", padx=pad, pady=pad)
        self.api_key_var = tk.StringVar(value=self.config_data.get("steamgriddb_api_key", ""))
        tk.Entry(frame, textvariable=self.api_key_var).grid(row=2, column=1, padx=pad, pady=pad, sticky="ew")

        # Game folders
        tk.Label(frame, text="Game Folders:").grid(row=3, column=0, sticky="nw", padx=pad, pady=pad)
        self.game_folders_listbox = tk.Listbox(frame, height=6)
        self.game_folders_listbox.grid(row=3, column=1, sticky="nsew", padx=pad, pady=pad)
        frame.grid_rowconfigure(3, weight=1) 
        
        for gf in self.config_data.get("game_folders", []):
            self.game_folders_listbox.insert(tk.END, gf)
        
        btn_frame = tk.Frame(frame)
        btn_frame.grid(row=3, column=2, sticky="n", padx=pad, pady=pad)
        tk.Button(btn_frame, text="Add", command=self.add_game_folder).pack(pady=2, fill="x")
        tk.Button(btn_frame, text="Remove", command=self.remove_game_folder).pack(pady=2, fill="x")
        
        tk.Button(frame, text="Save Config", command=self.save_config_file, bg="#4CAF50", fg="white").grid(row=4, column=1, columnspan=2, pady=10, padx=pad, sticky="e")

    def browse_steam_path(self):
        path = filedialog.askdirectory()
        if path:
            self.steam_path_var.set(path)

    def browse_grid_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.grid_folder_var.set(path)

    def add_game_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.game_folders_listbox.insert(tk.END, path)

    def remove_game_folder(self):
        selected = self.game_folders_listbox.curselection()
        for idx in reversed(selected):
            self.game_folders_listbox.delete(idx)

    def save_config_file(self):
        self.config_data["steam_user_data_path"] = self.steam_path_var.get()
        self.config_data["grid_folder"] = self.grid_folder_var.get()
        self.config_data["steamgriddb_api_key"] = self.api_key_var.get()
        self.config_data["game_folders"] = list(self.game_folders_listbox.get(0, tk.END))
        save_config(self.config_data)
        self.log("Config saved.")
        messagebox.showinfo("Config", "Configuration saved successfully.")

    # ---------------- Overrides Tab ----------------
    def load_overrides_tab(self):
        frame = self.tab_overrides
        
        btn_frame = tk.Frame(frame)
        btn_frame.pack(pady=5, fill="x")
        tk.Button(btn_frame, text="Reload Overrides", command=self.reload_overrides).pack(side="left", padx=5)
        tk.Button(btn_frame, text="Save Overrides", command=self.save_overrides_file, bg="#2196F3", fg="white").pack(side="left", padx=5)

        self.override_tree = ttk.Treeview(frame, columns=("path", "name", "exe"), show="headings")
        self.override_tree.heading("path", text="Game Path")
        self.override_tree.heading("name", text="Override Name")
        self.override_tree.heading("exe", text="Override .exe")
        self.override_tree.column("path", width=400)
        self.override_tree.column("name", width=200)
        self.override_tree.column("exe", width=300)

        self.override_tree.pack(fill="both", expand=True, padx=5, pady=5)
        self.reload_overrides()

    def reload_overrides(self):
        self.overrides = load_overrides()
        self.override_tree.delete(*self.override_tree.get_children())
        for path, vals in self.overrides.items():
            self.override_tree.insert("", tk.END, values=(path, vals.get("name", ""), vals.get("exe", "")))
        self.log("Overrides loaded.")

    def save_overrides_file(self):
        new_overrides = {}
        for iid in self.override_tree.get_children():
            path, name, exe = self.override_tree.item(iid)["values"]
            new_overrides[path] = {"name": name, "exe": exe}
        save_overrides(new_overrides)
        self.log("Overrides saved.")
        messagebox.showinfo("Overrides", "Overrides saved successfully.")

    # ---------------- Games Tab ----------------
    def load_games_tab(self):
        frame = self.tab_games

        # --- Button Frame ---
        btn_frame = tk.Frame(frame)
        btn_frame.pack(pady=5, fill="x")
        
        tk.Button(btn_frame, text="Scan Games", command=self.scan_games_thread, bg="#FF9800", fg="white").pack(side="left", padx=5)
        tk.Button(btn_frame, text="Sync & Download Images", command=self.sync_games_thread, bg="#4CAF50", fg="white").pack(side="left", padx=5)
        
        # --- Checkbox for shortcuts.vdf ---
        self.write_shortcuts_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            btn_frame, 
            text="Create/Update Steam shortcuts.vdf", 
            variable=self.write_shortcuts_var
        ).pack(side="left", padx=10)
        
        # --- Clear Cache Button ---
        tk.Button(btn_frame, text="Clear Cache", command=self.clear_cache_and_ui, bg="#f44336", fg="white").pack(side="right", padx=5)

        # --- Scrollable canvas for games ---
        self.canvas = tk.Canvas(frame)
        self.scrollbar = tk.Scrollbar(frame, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas_frame_id = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.bind("<Configure>", self.on_canvas_configure)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

    def on_canvas_configure(self, event):
        canvas_width = event.width
        self.canvas.itemconfig(self.canvas_frame_id, width=canvas_width)

    def clear_cache_and_ui(self):
        """Clears the cache file, in-memory list, and UI."""
        if not messagebox.askyesno("Clear Cache", "Are you sure you want to clear the games cache? This will remove the current list, and you will need to scan again."):
            return
        
        if clear_games_cache():
            self.log("Games cache cleared.")
        else:
            self.log("Error clearing games cache file.")
        
        self.games = []
        self.clear_game_list()
        
        # Add a label to show it's empty
        empty_label = tk.Label(self.scrollable_frame, text="Cache cleared. Click 'Scan Games' to repopulate.", font=("Helvetica", 14))
        empty_label.pack(pady=50)

    def scan_games_thread(self):
        # Simple loading indicator
        self.clear_game_list()
        loading_label = tk.Label(self.scrollable_frame, text="Scanning... Please wait.", font=("Helvetica", 16))
        loading_label.pack(pady=50)
        self.tabs.select(self.tab_games) # Switch to games tab
        
        def run_scan():
            game_folders = list(self.game_folders_listbox.get(0, tk.END))
            self.log("Scanning games...")
            self.games = scan_games(game_folders, api_key=self.api_key_var.get(), fetch_images=True)
            self.log(f"Found {len(self.games)} games.")
            
            # Save results to cache
            save_games_cache(self.games)
            self.log("Saved games to cache.")
            
            # Update UI back on the main thread
            self.after(0, self.populate_game_list)

        threading.Thread(target=run_scan, daemon=True).start()

    def populate_game_list(self):
        self.clear_game_list() # Clear "Scanning..." or "Cache cleared" label
        
        if not self.games:
            empty_label = tk.Label(self.scrollable_frame, text="No games found. Check config and scan.", font=("Helvetica", 14))
            empty_label.pack(pady=50)
            return

        for idx, g in enumerate(self.games):
            frame = tk.Frame(self.scrollable_frame, relief="ridge", bd=1)
            frame.pack(fill="x", padx=5, pady=3)

            # --- Thumbnail Frame (Fixed Size) ---
            thumb_frame = tk.Frame(frame, width=THUMB_SIZE[0], height=THUMB_SIZE[1], relief="sunken", bd=1)
            thumb_frame.pack_propagate(False) 
            thumb_frame.pack(side="left", padx=5, pady=5)

            img_label = tk.Label(thumb_frame, text="No Image", bg="#333", fg="white")
            img_label.pack(fill="both", expand=True)
            g["_img_label"] = img_label 

            thumb_url = g.get("grid_url") or g.get("hero_url") or g.get("logo_url")
            if thumb_url:
                threading.Thread(target=self.fetch_and_set_thumbnail, args=(thumb_url, img_label, idx), daemon=True).start()

            # --- Info & Overrides Frame (Using Grid) ---
            info_frame = tk.Frame(frame)
            info_frame.pack(side="left", fill="x", expand=True, padx=5, pady=5)
            info_frame.grid_columnconfigure(1, weight=1) 
            pad_x = 5

            tk.Label(info_frame, text=f"Folder: {g['folder']}", wraplength=700, justify="left").grid(row=0, column=0, columnspan=2, sticky="w", padx=pad_x)
            tk.Label(info_frame, text=f"AppID: {g['appid']}  SGDB ID: {g['steamgriddb_id']}").grid(row=1, column=0, columnspan=2, sticky="w", padx=pad_x)

            tk.Label(info_frame, text="Override Name:").grid(row=2, column=0, sticky="w", padx=pad_x, pady=(5,0))
            name_var = tk.StringVar(value=g.get("override_name") or g.get("inferred_name"))
            tk.Entry(info_frame, textvariable=name_var).grid(row=2, column=1, sticky="ew", padx=pad_x, pady=(5,0))
            g["_name_var"] = name_var

            tk.Label(info_frame, text="Override .exe:").grid(row=3, column=0, sticky="w", padx=pad_x)
            exe_var = tk.StringVar(value=g.get("exe") or "")
            tk.Entry(info_frame, textvariable=exe_var).grid(row=3, column=1, sticky="ew", padx=pad_x)
            g["_exe_var"] = exe_var

    def sync_games_thread(self):
        self.tabs.select(self.tab_logs) # Switch to logs tab
        self.log("Syncing... Please wait.")
        threading.Thread(target=self.sync_games, daemon=True).start()

    def clear_game_list(self):
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()
        self.thumbnails.clear()

    def fetch_and_set_thumbnail(self, url, img_label, idx):
        try:
            r = requests.get(url, timeout=15)
            if r.status_code == 200:
                img_data = r.content
                image = Image.open(io.BytesIO(img_data))
                image = ImageOps.fit(image, THUMB_SIZE, Image.Resampling.LANCZOS)
                img = ImageTk.PhotoImage(image)
                
                self.thumbnails[idx] = img
                self.after(0, img_label.configure, {"image": img, "text": "", "bg": "black"})
        except Exception as e:
            self.log(f"Error fetching thumb: {e}")
            pass 

    def sync_games(self):
        self.log("Syncing games...")
        # update overrides from UI and save them
        try:
            for g in self.games:
                if "_name_var" in g and "_exe_var" in g:
                    override_name = g["_name_var"].get().strip()
                    override_exe = g["_exe_var"].get().strip()
                    
                    # Update in-memory list before saving to cache
                    g["override_name"] = override_name
                    g["exe"] = override_exe
                    
                    if override_name or override_exe:
                        self.overrides[g["path"]] = {"name": override_name, "exe": override_exe}
            
            save_overrides(self.overrides)
            self.log("Local overrides saved.")
            
            # Save updated game list (with new overrides) to cache
            save_games_cache(self.games)
            self.log("Updated games cache with new overrides.")
            
        except Exception as e:
            self.log(f"Error saving overrides: {e}")

        game_folders = list(self.game_folders_listbox.get(0, tk.END))
        grid_folder = self.grid_folder_var.get()
        api_key = self.api_key_var.get()
        
        # Get value from the checkbox
        should_write_shortcuts = self.write_shortcuts_var.get()
        if should_write_shortcuts:
            self.log("WARNING: Modifying shortcuts.vdf is enabled.")
        
        if not all([game_folders, grid_folder, api_key]):
            self.log("Error: Missing config. Please check Config tab.")
            self.after(0, messagebox.showerror, *("Error", "Missing configuration. Please set Game Folders, Grid Folder, and API Key."))
            return

        result = sync_and_update_shortcuts(
            game_folders, 
            api_key=api_key, 
            config_grid_folder=grid_folder, 
            write_shortcuts=should_write_shortcuts # Use the checkbox value
        )
        
        self.log(f"Downloaded {result['downloaded']} images. Errors: {len(result['errors'])}")
        if result["errors"]:
            self.log("--- ERRORS ---")
            self.log("\n".join(result["errors"]))
            self.log("--- END ERRORS ---")
        
        self.log("Sync complete.")
        self.after(0, messagebox.showinfo, *("Sync Complete", "Sync and download complete. Check logs for details."))
        self.after(0, self.reload_overrides) # Refresh overrides tab

    # ---------------- Logs Tab ----------------
    def load_logs_tab(self):
        """Creates the log text box."""
        self.log_text = tk.Text(self.tab_logs, height=20, state="disabled", wrap="word")
        log_scroll = tk.Scrollbar(self.tab_logs, command=self.log_text.yview)
        self.log_text.config(yscrollcommand=log_scroll.set)
        
        log_scroll.pack(side="right", fill="y")
        self.log_text.pack(fill="both", expand=True)

    def log(self, message):
        if not hasattr(self, "log_text"):
            return 
        
        def _do_log():
            self.log_text.config(state="normal")
            self.log_text.insert("end", str(message) + "\n")
            self.log_text.see("end")
            self.log_text.config(state="disabled")
        
        try:
            self.after(0, _do_log)
        except:
            pass # App closing

# ---------------- Main ----------------
if __name__ == "__main__":
    # Make sure 'core.py' exists
    if not os.path.exists("core.py"):
        print("ERROR: 'core.py' not found.")
        print("Please ensure your backend code is saved as 'core.py' in the same directory.")
    else:
        app = SteamGridManager()
        app.mainloop()