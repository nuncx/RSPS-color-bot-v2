import os
import json
import time
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox, simpledialog
from typing import Optional, List
from PIL import Image, ImageTk
import cv2
from datetime import datetime

from .config import BotConfig, ROI, ColorSpec
from .bot import VeladorBot
from .overlay import OverlayWindow


class BotGUI:
    def __init__(self, root):
        self.root = root
        self.cfg = BotConfig()
        self.bot = VeladorBot(self.cfg)
        self.overlay_win: Optional[OverlayWindow] = None

        # Profiles dir
        self.profiles_dir = os.path.join(os.getcwd(), "profiles")
        os.makedirs(self.profiles_dir, exist_ok=True)

        # Window setup
        self.root.title("Velador ColorBot")
        self.root.geometry("1000x700")
        self.root.configure(bg="#2b2b2b")

        # State
        self._status_after_id = None

        self.build_ui()
        self.schedule_status_refresh()

        # Hotkeys
        self.root.bind("<F7>", lambda e: self.on_stop())
        self.root.bind("<F8>", lambda e: self.on_toggle_pause())

    def build_ui(self):
        # Main frame
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Window title section
        title_frame = ttk.LabelFrame(main_frame, text="Window Settings")
        title_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(title_frame, text="Window Title:").pack(side="left", padx=5)
        self.title_var = tk.StringVar(value=self.cfg.window_title)
        ttk.Entry(title_frame, textvariable=self.title_var, width=40).pack(side="left", padx=5)
        ttk.Button(title_frame, text="Focus Window", command=self.on_focus).pack(side="left", padx=5)

        # Two column layout
        columns_frame = ttk.Frame(main_frame)
        columns_frame.pack(fill="both", expand=True)

        left_frame = ttk.Frame(columns_frame)
        left_frame.pack(side="left", fill="both", expand=True, padx=(0, 5))

        right_frame = ttk.Frame(columns_frame)
        right_frame.pack(side="right", fill="both", expand=True, padx=(5, 0))

        # Colors section
        colors_frame = ttk.LabelFrame(left_frame, text="Colors")
        colors_frame.pack(fill="x", pady=(0, 10))

        # Tile color
        tile_frame = ttk.Frame(colors_frame)
        tile_frame.pack(fill="x", padx=5, pady=5)
        ttk.Label(tile_frame, text="Tile Color:").pack(side="left")
        ttk.Button(tile_frame, text="Pick Color", command=self.pick_tile_color).pack(side="left", padx=5)
        ttk.Button(tile_frame, text="Screenshot", command=lambda: self.open_screenshot_picker("tile")).pack(side="left", padx=5)
        self.tile_preview = tk.Label(tile_frame, width=10, height=2, bg=self.rgb_to_hex(self.cfg.tile_color.rgb))
        self.tile_preview.pack(side="left", padx=5)

        # Monster colors
        monster_frame = ttk.Frame(colors_frame)
        monster_frame.pack(fill="x", padx=5, pady=5)
        ttk.Label(monster_frame, text="Monster Colors:").pack(anchor="w")
        
        listbox_frame = ttk.Frame(monster_frame)
        listbox_frame.pack(fill="x", pady=5)
        
        self.monster_listbox = tk.Listbox(listbox_frame, height=4, selectmode="extended")
        self.monster_listbox.pack(side="left", fill="both", expand=True)
        
        monster_buttons = ttk.Frame(listbox_frame)
        monster_buttons.pack(side="right", padx=(5, 0))
        ttk.Button(monster_buttons, text="Add Screenshot", command=lambda: self.open_screenshot_picker("monster")).pack(fill="x", pady=2)
        ttk.Button(monster_buttons, text="Add Color", command=self.add_monster_color).pack(fill="x", pady=2)
        ttk.Button(monster_buttons, text="Remove", command=self.remove_monster_color).pack(fill="x", pady=2)

        self.refresh_monster_listbox()

        # Detection settings
        detection_frame = ttk.LabelFrame(left_frame, text="Detection Settings")
        detection_frame.pack(fill="x", pady=(0, 10))

        # Tolerances
        tol_frame = ttk.Frame(detection_frame)
        tol_frame.pack(fill="x", padx=5, pady=5)

        ttk.Label(tol_frame, text="RGB Tolerance:").grid(row=0, column=0, sticky="w", padx=5)
        self.rgb_tol_var = tk.IntVar(value=self.cfg.tile_color.tol_rgb)
        ttk.Spinbox(tol_frame, from_=0, to=50, textvariable=self.rgb_tol_var, width=10).grid(row=0, column=1, padx=5)

        ttk.Label(tol_frame, text="Hue Tolerance:").grid(row=1, column=0, sticky="w", padx=5)
        self.hue_tol_var = tk.IntVar(value=self.cfg.tile_color.tol_h)
        ttk.Spinbox(tol_frame, from_=0, to=20, textvariable=self.hue_tol_var, width=10).grid(row=1, column=1, padx=5)

        ttk.Label(tol_frame, text="SV Tolerance:").grid(row=2, column=0, sticky="w", padx=5)
        self.sv_tol_var = tk.IntVar(value=self.cfg.tile_color.tol_s)
        ttk.Spinbox(tol_frame, from_=0, to=100, textvariable=self.sv_tol_var, width=10).grid(row=2, column=1, padx=5)

        # Other detection settings
        other_frame = ttk.Frame(detection_frame)
        other_frame.pack(fill="x", padx=5, pady=5)

        ttk.Label(other_frame, text="Search Step:").grid(row=0, column=0, sticky="w", padx=5)
        self.step_var = tk.IntVar(value=self.cfg.search_step)
        ttk.Spinbox(other_frame, from_=1, to=10, textvariable=self.step_var, width=10).grid(row=0, column=1, padx=5)

        ttk.Label(other_frame, text="Monster Radius:").grid(row=1, column=0, sticky="w", padx=5)
        self.radius_var = tk.IntVar(value=self.cfg.around_tile_radius)
        ttk.Spinbox(other_frame, from_=10, to=200, textvariable=self.radius_var, width=10).grid(row=1, column=1, padx=5)

        ttk.Label(other_frame, text="Scan Interval:").grid(row=2, column=0, sticky="w", padx=5)
        self.interval_var = tk.DoubleVar(value=self.cfg.scan_interval)
        ttk.Spinbox(other_frame, from_=0.1, to=2.0, increment=0.1, textvariable=self.interval_var, width=10).grid(row=2, column=1, padx=5)

        # ROI Settings
        roi_frame = ttk.LabelFrame(right_frame, text="ROI Settings")
        roi_frame.pack(fill="x", pady=(0, 10))

        self.use_roi_var = tk.BooleanVar(value=self.cfg.use_roi_only)
        ttk.Checkbutton(roi_frame, text="Use ROI Only", variable=self.use_roi_var).pack(anchor="w", padx=5, pady=2)
        ttk.Button(roi_frame, text="Set ROI", command=self.set_roi).pack(anchor="w", padx=5, pady=2)

        self.use_search_roi_var = tk.BooleanVar(value=self.cfg.use_search_roi_only)
        ttk.Checkbutton(roi_frame, text="Use Search ROI Only", variable=self.use_search_roi_var).pack(anchor="w", padx=5, pady=2)
        ttk.Button(roi_frame, text="Set Search ROI", command=self.set_search_roi).pack(anchor="w", padx=5, pady=2)

        # HP Bar Settings
        hp_frame = ttk.LabelFrame(right_frame, text="HP Bar Detection")
        hp_frame.pack(fill="x", pady=(0, 10))

        self.hp_detect_var = tk.BooleanVar(value=self.cfg.hpbar_detect_enabled)
        ttk.Checkbutton(hp_frame, text="Enable HP Detection", variable=self.hp_detect_var).pack(anchor="w", padx=5, pady=2)

        hp_color_frame = ttk.Frame(hp_frame)
        hp_color_frame.pack(fill="x", padx=5, pady=2)
        ttk.Label(hp_color_frame, text="HP Color:").pack(side="left")
        ttk.Button(hp_color_frame, text="Screenshot", command=lambda: self.open_screenshot_picker("hpbar")).pack(side="left", padx=5)
        self.hp_preview = tk.Label(hp_color_frame, width=10, height=1, bg=self.rgb_to_hex(self.cfg.hpbar_color.rgb))
        self.hp_preview.pack(side="left", padx=5)

        ttk.Button(hp_frame, text="Set HP ROI", command=self.set_hp_roi).pack(anchor="w", padx=5, pady=2)

        # Overlay Settings
        overlay_frame = ttk.LabelFrame(right_frame, text="Overlay")
        overlay_frame.pack(fill="x", pady=(0, 10))

        self.debug_var = tk.BooleanVar(value=self.cfg.debug_overlay)
        ttk.Checkbutton(overlay_frame, text="Show Debug Overlay", variable=self.debug_var, command=self.toggle_overlay).pack(anchor="w", padx=5, pady=2)

        # Profiles
        profile_frame = ttk.LabelFrame(right_frame, text="Profiles")
        profile_frame.pack(fill="x", pady=(0, 10))

        profile_select_frame = ttk.Frame(profile_frame)
        profile_select_frame.pack(fill="x", padx=5, pady=5)

        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(profile_select_frame, textvariable=self.profile_var, values=self.list_profiles(), state="readonly")
        self.profile_combo.pack(side="left", fill="x", expand=True)

        profile_buttons = ttk.Frame(profile_frame)
        profile_buttons.pack(fill="x", padx=5, pady=2)
        ttk.Button(profile_buttons, text="Load", command=self.load_profile).pack(side="left", padx=2)
        ttk.Button(profile_buttons, text="Save", command=self.save_profile).pack(side="left", padx=2)
        ttk.Button(profile_buttons, text="Refresh", command=self.refresh_profiles).pack(side="left", padx=2)

        # Control buttons
        control_frame = ttk.Frame(main_frame)
        control_frame.pack(fill="x", pady=10)

        ttk.Button(control_frame, text="Start Bot", command=self.on_start).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Stop Bot", command=self.on_stop).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Pause/Resume", command=self.on_toggle_pause).pack(side="left", padx=5)

        # Status and log
        status_frame = ttk.LabelFrame(main_frame, text="Status & Log")
        status_frame.pack(fill="both", expand=True, pady=(10, 0))

        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(status_frame, textvariable=self.status_var).pack(anchor="w", padx=5, pady=2)

        log_frame = ttk.Frame(status_frame)
        log_frame.pack(fill="both", expand=True, padx=5, pady=5)

        self.log_text = tk.Text(log_frame, height=8, wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)

        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

    def pick_tile_color(self):
        color = colorchooser.askcolor(title="Choose Tile Color")
        if color and color[0]:
            r, g, b = map(int, color[0])
            self.cfg.tile_color.rgb = (r, g, b)
            self.tile_preview.configure(bg=self.rgb_to_hex((r, g, b)))
            self.log(f"Tile color set to: {(r, g, b)}")

    def add_monster_color(self):
        color = colorchooser.askcolor(title="Choose Monster Color")
        if color and color[0]:
            r, g, b = map(int, color[0])
            new_color = ColorSpec((r, g, b))
            self.cfg.monster_colors.append(new_color)
            self.refresh_monster_listbox()
            self.log(f"Monster color added: {(r, g, b)}")

    def remove_monster_color(self):
        selection = self.monster_listbox.curselection()
        if selection:
            for i in reversed(selection):
                if i < len(self.cfg.monster_colors):
                    del self.cfg.monster_colors[i]
            self.refresh_monster_listbox()
            self.log("Selected monster colors removed")

    def refresh_monster_listbox(self):
        self.monster_listbox.delete(0, tk.END)
        for i, color in enumerate(self.cfg.monster_colors):
            self.monster_listbox.insert(tk.END, f"Color {i+1}: RGB{color.rgb}")

    def load_profile(self):
        profile_name = self.profile_var.get()
        if not profile_name:
            messagebox.showwarning("No Profile", "Please select a profile to load")
            return
        
        try:
            profile_path = os.path.join(self.profiles_dir, profile_name)
            with open(profile_path, 'r') as f:
                data = json.load(f)
            
            # Load window title
            if 'window_title' in data:
                self.cfg.window_title = data['window_title']
                self.title_var.set(data['window_title'])
            
            # Load tile color
            if 'tile_color' in data:
                tile_data = data['tile_color']
                self.cfg.tile_color.rgb = tuple(tile_data['rgb'])
                self.cfg.tile_color.tol_rgb = tile_data['tol_rgb']
                self.cfg.tile_color.tol_h = tile_data['tol_h']
                self.cfg.tile_color.tol_s = tile_data['tol_s']
                self.cfg.tile_color.tol_v = tile_data['tol_v']
                self.tile_preview.configure(bg=self.rgb_to_hex(self.cfg.tile_color.rgb))
            
            # Load monster colors
            if 'monster_colors' in data:
                self.cfg.monster_colors = []
                for color_data in data['monster_colors']:
                    color = ColorSpec(
                        rgb=tuple(color_data['rgb']),
                        tol_rgb=color_data['tol_rgb'],
                        tol_h=color_data['tol_h'],
                        tol_s=color_data['tol_s'],
                        tol_v=color_data['tol_v']
                    )
                    self.cfg.monster_colors.append(color)
                self.refresh_monster_listbox()
            
            # Load other settings
            if 'search_step' in data:
                self.cfg.search_step = data['search_step']
                self.step_var.set(data['search_step'])
            
            if 'around_tile_radius' in data:
                self.cfg.around_tile_radius = data['around_tile_radius']
                self.radius_var.set(data['around_tile_radius'])
            
            if 'scan_interval' in data:
                self.cfg.scan_interval = data['scan_interval']
                self.interval_var.set(data['scan_interval'])
            
            self.log(f"Profile loaded: {profile_name}")
            self.status_var.set(f"Loaded profile: {profile_name}")
        except Exception as e:
            self.log(f"Error loading profile: {e}")
            messagebox.showerror("Load Error", f"Failed to load profile: {e}")

    def save_profile(self):
        profile_name = simpledialog.askstring("Save Profile", "Enter profile name:")
        if not profile_name:
            return
        
        if not profile_name.endswith('.json'):
            profile_name += '.json'
        
        try:
            self.sync_config()
            
            # Prepare profile data
            profile_data = {
                'window_title': self.cfg.window_title,
                'tile_color': {
                    'rgb': self.cfg.tile_color.rgb,
                    'tol_rgb': self.cfg.tile_color.tol_rgb,
                    'tol_h': self.cfg.tile_color.tol_h,
                    'tol_s': self.cfg.tile_color.tol_s,
                    'tol_v': self.cfg.tile_color.tol_v
                },
                'monster_colors': [
                    {
                        'rgb': color.rgb,
                        'tol_rgb': color.tol_rgb,
                        'tol_h': color.tol_h,
                        'tol_s': color.tol_s,
                        'tol_v': color.tol_v
                    } for color in self.cfg.monster_colors
                ],
                'search_step': self.cfg.search_step,
                'around_tile_radius': self.cfg.around_tile_radius,
                'scan_interval': self.cfg.scan_interval
            }
            
            profile_path = os.path.join(self.profiles_dir, profile_name)
            with open(profile_path, 'w') as f:
                json.dump(profile_data, f, indent=2)
            
            self.log(f"Profile saved: {profile_name}")
            self.status_var.set(f"Saved profile: {profile_name}")
            self.refresh_profiles()
        except Exception as e:
            self.log(f"Error saving profile: {e}")
            messagebox.showerror("Save Error", f"Failed to save profile: {e}")

    def refresh_profiles(self):
        try:
            profiles = self.list_profiles()
            self.profile_combo['values'] = profiles
            self.log("Profile list refreshed")
        except Exception as e:
            self.log(f"Error refreshing profiles: {e}")

    def toggle_overlay(self):
        if self.debug_var.get():
            if not self.overlay_win:
                try:
                    self.overlay_win = OverlayWindow(self.bot)
                except Exception as e:
                    self.log(f"Overlay error: {e}")
                    self.debug_var.set(False)
                    return
            try:
                self.overlay_win.show()
                self.log("Debug overlay enabled")
            except Exception as e:
                self.log(f"Failed to show overlay: {e}")
                self.debug_var.set(False)
        else:
            if self.overlay_win:
                try:
                    self.overlay_win.hide()
                    self.log("Debug overlay disabled")
                except Exception as e:
                    self.log(f"Failed to hide overlay: {e}")

    def rgb_to_hex(self, rgb):
        try:
            r, g, b = rgb
            return f"#{r:02x}{g:02x}{b:02x}"
        except:
            return "#ff0000"

    def open_screenshot_picker(self, target):
        self.sync_config()
        
        # Focus the target window
        success = self.bot.cap.focus_window(self.cfg.window_title)
        if not success:
            self.log("Could not focus target window")
            return
        
        time.sleep(0.5)  # Give time to focus window
        
        try:
            # Capture screenshot
            bbox = self.bot.cap.get_window_bbox()
            frame = self.bot.cap.capture(bbox)
            
            # Convert to RGB for display
            if len(frame.shape) == 3 and frame.shape[2] == 3:
                # BGR to RGB
                display_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            else:
                display_frame = frame
            
            # Create picker window
            self.create_color_picker_window(display_frame, frame, target)
            
        except Exception as e:
            self.log(f"Screenshot error: {e}")

    def create_color_picker_window(self, display_frame, original_frame, target):
        # Create new window for color picking
        picker_window = tk.Toplevel(self.root)
        picker_window.title(f"Pick {target} color - Click on the color you want")
        picker_window.attributes("-topmost", True)
        
        # Convert to PIL Image for tkinter
        pil_image = Image.fromarray(display_frame)
        
        # Scale image if too large
        max_size = 800
        if pil_image.width > max_size or pil_image.height > max_size:
            ratio = min(max_size/pil_image.width, max_size/pil_image.height)
            new_size = (int(pil_image.width * ratio), int(pil_image.height * ratio))
            pil_image = pil_image.resize(new_size, Image.Resampling.LANCZOS)
            scale_factor = ratio
        else:
            scale_factor = 1.0
        
        # Create PhotoImage
        photo = ImageTk.PhotoImage(pil_image)
        
        # Canvas for image display
        canvas = tk.Canvas(picker_window, width=pil_image.width, height=pil_image.height)
        canvas.pack()
        canvas.create_image(0, 0, anchor=tk.NW, image=photo)
        
        # Preview label
        preview_label = tk.Label(picker_window, text="Move mouse to see color", height=2)
        preview_label.pack(fill=tk.X, padx=5, pady=5)
        
        # Mouse event handlers
        def on_mouse_move(event):
            try:
                # Calculate original pixel coordinates
                orig_x = int(event.x / scale_factor)
                orig_y = int(event.y / scale_factor)
                
                if (0 <= orig_x < original_frame.shape[1] and 
                    0 <= orig_y < original_frame.shape[0]):
                    
                    # Get pixel color (BGR format)
                    b, g, r = original_frame[orig_y, orig_x]
                    rgb = (int(r), int(g), int(b))
                    
                    # Update preview
                    hex_color = self.rgb_to_hex(rgb)
                    preview_label.config(text=f"RGB: {rgb}", bg=hex_color)
            except Exception:
                pass
        
        def on_mouse_click(event):
            try:
                # Calculate original pixel coordinates
                orig_x = int(event.x / scale_factor)
                orig_y = int(event.y / scale_factor)
                
                if (0 <= orig_x < original_frame.shape[1] and 
                    0 <= orig_y < original_frame.shape[0]):
                    
                    # Get pixel color (BGR format)
                    b, g, r = original_frame[orig_y, orig_x]
                    rgb = (int(r), int(g), int(b))
                    
                    # Process the picked color
                    self.on_color_picked(target, rgb)
                    picker_window.destroy()
            except Exception as e:
                self.log(f"Color pick error: {e}")
                picker_window.destroy()
        
        # Bind events
        canvas.bind("<Motion>", on_mouse_move)
        canvas.bind("<Button-1>", on_mouse_click)
        
        # Keep reference to photo to prevent garbage collection
        canvas.image = photo
        
        # Instructions
        instruction_label = tk.Label(picker_window, text="Move mouse to preview color, click to select")
        instruction_label.pack(pady=5)

    def on_color_picked(self, target, rgb):
        if target == "tile":
            self.cfg.tile_color.rgb = rgb
            self.tile_preview.configure(bg=self.rgb_to_hex(rgb))
        elif target == "monster":
            new_color = ColorSpec(rgb)
            self.cfg.monster_colors.append(new_color)
            self.refresh_monster_listbox()
        elif target == "hpbar":
            self.cfg.hpbar_color.rgb = rgb
            self.hp_preview.configure(bg=self.rgb_to_hex(rgb))
        self.log(f"{target.capitalize()} color picked: {rgb}")

    def set_roi(self):
        self.log("Setting ROI - click two corners")
        # Implementation for ROI setting
        pass

    def set_search_roi(self):
        self.log("Setting Search ROI - click two corners")
        # Implementation for search ROI setting
        pass

    def set_hp_roi(self):
        self.log("Setting HP ROI - click two corners")
        # Implementation for HP ROI setting
        pass

    def list_profiles(self):
        try:
            files = [f for f in os.listdir(self.profiles_dir) if f.endswith('.json')]
            return files
        except:
            return []

    def sync_config(self):
        # Sync GUI values to config
        self.cfg.window_title = self.title_var.get()
        
        # Update tolerances for all colors
        rgb_tol = self.rgb_tol_var.get()
        hue_tol = self.hue_tol_var.get()
        sv_tol = self.sv_tol_var.get()
        
        self.cfg.tile_color.tol_rgb = rgb_tol
        self.cfg.tile_color.tol_h = hue_tol
        self.cfg.tile_color.tol_s = sv_tol
        self.cfg.tile_color.tol_v = sv_tol
        
        for color in self.cfg.monster_colors:
            color.tol_rgb = rgb_tol
            color.tol_h = hue_tol
            color.tol_s = sv_tol
            color.tol_v = sv_tol
        
        self.cfg.hpbar_color.tol_rgb = rgb_tol
        self.cfg.hpbar_color.tol_h = hue_tol
        self.cfg.hpbar_color.tol_s = sv_tol
        self.cfg.hpbar_color.tol_v = sv_tol
        
        # Other settings
        self.cfg.search_step = self.step_var.get()
        self.cfg.around_tile_radius = self.radius_var.get()
        self.cfg.scan_interval = self.interval_var.get()
        self.cfg.use_roi_only = self.use_roi_var.get()
        self.cfg.use_search_roi_only = self.use_search_roi_var.get()
        self.cfg.hpbar_detect_enabled = self.hp_detect_var.get()
        self.cfg.debug_overlay = self.debug_var.get()

    def on_focus(self):
        self.sync_config()
        success = self.bot.cap.focus_window(self.cfg.window_title)
        if success:
            self.log("Window focused successfully")
        else:
            self.log("Failed to focus window")

    def on_start(self):
        self.sync_config()
        try:
            self.bot.start()
            self.log("Bot started")
        except Exception as e:
            self.log(f"Error starting bot: {e}")
            messagebox.showerror("Start Error", f"Failed to start bot: {e}")

    def on_stop(self):
        try:
            self.bot.stop()
            self.log("Bot stopped")
        except Exception as e:
            self.log(f"Error stopping bot: {e}")

    def on_toggle_pause(self):
        try:
            self.bot.toggle_pause()
            if hasattr(self.bot, '_paused') and self.bot._paused.is_set():
                self.log("Bot paused")
                self.status_var.set("Bot paused")
            else:
                self.log("Bot resumed")
                self.status_var.set("Bot resumed")
        except Exception as e:
            self.log(f"Error toggling pause: {e}")

    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        full_message = f"[{timestamp}] {message}"
        self.log_text.insert(tk.END, full_message + "\n")
        self.log_text.see(tk.END)
        print(full_message)

    def update_status(self):
        try:
            # Check for running status
            is_running = False
            if hasattr(self.bot, '_running'):
                is_running = self.bot._running.is_set()
            elif hasattr(self.bot, '_thread'):
                is_running = self.bot._thread and self.bot._thread.is_alive()
            
            # Check for paused status
            is_paused = False
            if hasattr(self.bot, '_paused'):
                is_paused = self.bot._paused.is_set()
            
            # Set status
            if is_running and is_paused:
                self.status_var.set("Bot Paused")
            elif is_running:
                self.status_var.set("Bot Running")
            else:
                self.status_var.set("Bot Stopped")
        except Exception as e:
            self.status_var.set("Status Unknown")

    def schedule_status_refresh(self):
        self.update_status()
        self._status_after_id = self.root.after(500, self.schedule_status_refresh)