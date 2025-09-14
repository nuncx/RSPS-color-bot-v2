import os
import json
import time
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox, simpledialog
from typing import Optional, List, Dict, Tuple
from PIL import Image, ImageTk
import cv2
import numpy as np
from datetime import datetime

class ColorSpec:
    """Color specification with tolerance settings"""
    def __init__(self, rgb: Tuple[int, int, int], tol_rgb: int = 8, use_hsv: bool = True, 
                 tol_h: int = 4, tol_s: int = 30, tol_v: int = 30):
        self.rgb = rgb
        self.tol_rgb = tol_rgb
        self.use_hsv = use_hsv
        self.tol_h = tol_h
        self.tol_s = tol_s
        self.tol_v = tol_v

class ROI:
    """Region of interest on the screen"""
    def __init__(self, left: int, top: int, width: int, height: int):
        self.left = left
        self.top = top
        self.width = width
        self.height = height

class BotConfig:
    """Main configuration for the RSPS Color Bot"""
    def __init__(self):
        # Window title to focus
        self.window_title = "Velador - Donikk"

        # Run parameters
        self.scan_interval = 0.2
        self.search_step = 2

        # Colors
        self.tile_color = ColorSpec((255, 0, 0))  # Red by default

        # Multiple monster colors (OR detection)
        self.monster_colors = [
            ColorSpec((0, 255, 0)),       # Green by default
            ColorSpec((255, 255, 0)),     # Yellow by default
        ]

        self.extra_monster_color = ColorSpec((255, 255, 0))  # Yellow by default

        # Min area for contour filtering
        self.tile_min_area = 30
        self.monster_min_area = 20

        # Click/action
        self.around_tile_radius = 80
        self.click_delay = 0.05
        self.click_after_found_sleep = 0.4
        self.use_precise_mode = True

        # General ROI (optional)
        self.use_roi_only = False
        self.roi = None  # Optional[ROI]

        # Search ROI (strict detection area for tiles/monsters)
        self.search_roi = None  # Optional[ROI]
        self.use_search_roi_only = False

        # Overlay
        self.debug_overlay = False
        self.overlay_mode = "tile"  # "tile", "monster", "both"

        # HP bar detection (combat lock)
        self.hpbar_roi = None  # Optional[ROI]
        self.hpbar_color = ColorSpec((255, 0, 0))  # Red by default
        self.hpbar_min_area = 50
        self.hpbar_detect_enabled = True
        self.hpbar_min_pixel_matches = 150
        self.hpbar_hex = ""

        # Humanization & Limits
        self.humanize_on = True
        self.break_every_s = 180.0     # 0 = disabled
        self.break_duration_s = 4.0
        self.max_runtime_s = 0.0       # 0 = no limit

        # Anti-overclick
        self.min_monster_click_cooldown_s = 0.8
        self.min_monster_click_distance_px = 12

class MockBot:
    """Mock bot class for testing the GUI without actual bot functionality"""
    def __init__(self, cfg):
        self.cfg = cfg
        self._running = False
        self._paused = False
        self.last_frame_bbox = None
        self.last_tile_contours = None
        self.last_monster_contours = None
        self.in_combat = False
        self.cap = MockCapture()
    
    def start(self):
        self._running = True
        print("Bot started (mock)")
    
    def stop(self):
        self._running = False
        print("Bot stopped (mock)")
    
    def toggle_pause(self):
        self._paused = not self._paused
        print(f"Bot {'paused' if self._paused else 'resumed'} (mock)")

class MockCapture:
    """Mock capture class for testing"""
    def __init__(self):
        self._window_bbox = {"left": 0, "top": 0, "width": 800, "height": 600}
    
    def focus_window(self, title):
        print(f"Focusing window: {title} (mock)")
        return True
    
    def get_window_bbox(self):
        return self._window_bbox
    
    def capture(self, bbox):
        # Create a mock image with some colored shapes for testing
        h, w = bbox.get("height", 600), bbox.get("width", 800)
        img = np.zeros((h, w, 3), dtype=np.uint8)
        
        # Add some red "tiles"
        cv2.circle(img, (100, 100), 20, (0, 0, 255), -1)
        cv2.circle(img, (300, 200), 15, (0, 0, 255), -1)
        
        # Add some green "monsters"
        cv2.rectangle(img, (150, 150), (200, 200), (0, 255, 0), -1)
        cv2.rectangle(img, (350, 250), (400, 300), (0, 255, 0), -1)
        
        return img

class OverlayWindow(tk.Toplevel):
    """Debug overlay window to visualize detection"""
    def __init__(self, bot):
        super().__init__()
        self.bot = bot
        self.cfg = bot.cfg

        self.attributes("-topmost", True)
        self.overrideredirect(True)
        try:
            self.wm_attributes("-alpha", 0.35)
        except Exception:
            pass

        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        self.after_id = None
        self.bind("<Escape>", lambda e: self.destroy())

        self.loop_draw()

    def update_geometry(self):
        try:
            bbox = self.bot.last_frame_bbox
            if not bbox:
                return
            w = int(bbox.get("width", 0))
            h = int(bbox.get("height", 0))
            l = int(bbox.get("left", 0))
            t = int(bbox.get("top", 0))
            if w <= 0 or h <= 0:
                return
            self.geometry(f"{w}x{h}+{l}+{t}")
        except Exception as e:
            print("Overlay geometry error:", e, flush=True)

    def draw(self):
        try:
            self.canvas.delete("all")
            bbox = self.bot.last_frame_bbox
            if not bbox or bbox.get("width", 0) <= 0 or bbox.get("height", 0) <= 0:
                self.update_geometry()
                return

            self.update_geometry()

            step_tile = max(1, int(self.bot.cfg.search_step))
            step_mon = max(1, int(self.bot.cfg.search_step // 2) or 1)

            def draw_cnts(cnts, color, step):
                if not cnts:
                    return
                for cnt in cnts:
                    if cnt is None or len(cnt) == 0:
                        continue
                    pts = []
                    try:
                        for p in cnt[:, 0, :]:
                            x_small, y_small = int(p[0]), int(p[1])
                            x = x_small * step
                            y = y_small * step
                            pts.append((x, y))
                        if len(pts) >= 3:
                            self.canvas.create_polygon(pts, outline=color, fill="", width=2)
                    except Exception:
                        continue

            if self.cfg.overlay_mode in ("tile", "both"):
                draw_cnts(self.bot.last_tile_contours, "yellow", step_tile)

            if self.cfg.overlay_mode in ("monster", "both"):
                draw_cnts(self.bot.last_monster_contours, "cyan", step_mon)

            # General ROI (magenta)
            if getattr(self.cfg, "use_roi_only", False) and getattr(self.cfg, "roi", None):
                r = self.cfg.roi
                x0, y0 = r.left - bbox["left"], r.top - bbox["top"]
                self.canvas.create_rectangle(x0, y0, x0 + r.width, y0 + r.height, outline="magenta", width=2)

            # Search ROI (blue)
            search_roi = getattr(self.cfg, "search_roi", None)
            if getattr(self.cfg, "use_search_roi_only", False) and search_roi is not None:
                x0 = search_roi.left - bbox["left"]
                y0 = search_roi.top - bbox["top"]
                self.canvas.create_rectangle(x0, y0, x0 + search_roi.width, y0 + search_roi.height, outline="blue", width=2)

            # HP ROI (green) + ON/OFF
            hp_roi = getattr(self.bot.cfg, "hpbar_roi", None)
            if hp_roi:
                x0 = hp_roi.left - bbox["left"]
                y0 = hp_roi.top - bbox["top"]
                self.canvas.create_rectangle(x0, y0, x0 + hp_roi.width, y0 + hp_roi.height, outline="lime", width=2)
                hp_on = "ON" if getattr(self.bot, "in_combat", False) else "OFF"
                color = "lime" if hp_on == "ON" else "red"
                try:
                    self.canvas.create_text(
                        x0 + 5,
                        max(5, y0 - 10),
                        text=f"HP {hp_on}",
                        anchor="sw",
                        fill=color,
                        font=("Segoe UI", 10, "bold"),
                    )
                except Exception:
                    pass

        except Exception as e:
            print("Overlay draw error:", e, flush=True)

    def loop_draw(self):
        self.draw()
        self.after_id = self.after(250, self.loop_draw)

    def destroy(self):
        try:
            if self.after_id:
                self.after_cancel(self.after_id)
        except Exception:
            pass
        super().destroy()

    def hide(self):
        self.withdraw()

    def show(self):
        self.deiconify()
        self.loop_draw()

class EnhancedBotGUI:
    def __init__(self, root, use_mock=False):
        self.root = root
        self.cfg = BotConfig()
        
        # Use mock bot for testing if specified
        if use_mock:
            self.bot = MockBot(self.cfg)
        else:
            # Import the real bot class if available
            try:
                from rspsbot.core.bot import RSPSBot
                self.bot = RSPSBot(self.cfg)
            except ImportError:
                print("RSPSBot not found, using mock bot")
                self.bot = MockBot(self.cfg)
        
        self.overlay_win = None

        # Profiles dir
        self.profiles_dir = os.path.join(os.getcwd(), "profiles")
        os.makedirs(self.profiles_dir, exist_ok=True)

        # Window setup
        self.root.title("RSPS Color Bot")
        self.root.geometry("1000x700")
        self.root.configure(bg="#2b2b2b")

        # State
        self._status_after_id = None
        self._roi_selection_mode = None
        self._roi_selection_points = []

        self.build_ui()
        self.schedule_status_refresh()

        # Hotkeys
        self.root.bind("<F7>", lambda e: self.on_stop())
        self.root.bind("<F8>", lambda e: self.on_toggle_pause())
        self.root.bind("<F9>", lambda e: self.toggle_overlay())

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
        ttk.Button(title_frame, text="Test Detection", command=self.test_detection).pack(side="left", padx=5)

        # Create notebook for tabs
        notebook = ttk.Notebook(main_frame)
        notebook.pack(fill="both", expand=True, pady=5)
        
        # Tab 1: Colors & Detection
        colors_tab = ttk.Frame(notebook)
        notebook.add(colors_tab, text="Colors & Detection")
        
        # Tab 2: ROI Settings
        roi_tab = ttk.Frame(notebook)
        notebook.add(roi_tab, text="ROI Settings")
        
        # Tab 3: Bot Settings
        bot_tab = ttk.Frame(notebook)
        notebook.add(bot_tab, text="Bot Settings")
        
        # Tab 4: Profiles
        profiles_tab = ttk.Frame(notebook)
        notebook.add(profiles_tab, text="Profiles")

        # Build each tab
        self.build_colors_tab(colors_tab)
        self.build_roi_tab(roi_tab)
        self.build_bot_tab(bot_tab)
        self.build_profiles_tab(profiles_tab)

        # Control buttons
        control_frame = ttk.Frame(main_frame)
        control_frame.pack(fill="x", pady=10)

        ttk.Button(control_frame, text="Start Bot", command=self.on_start).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Stop Bot", command=self.on_stop).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Pause/Resume", command=self.on_toggle_pause).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Toggle Overlay (F9)", command=self.toggle_overlay).pack(side="left", padx=5)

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

    def build_colors_tab(self, parent):
        # Two column layout
        columns_frame = ttk.Frame(parent)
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

        # HP Bar color
        hp_color_frame = ttk.Frame(colors_frame)
        hp_color_frame.pack(fill="x", padx=5, pady=5)
        ttk.Label(hp_color_frame, text="HP Bar Color:").pack(side="left")
        ttk.Button(hp_color_frame, text="Pick Color", command=self.pick_hpbar_color).pack(side="left", padx=5)
        ttk.Button(hp_color_frame, text="Screenshot", command=lambda: self.open_screenshot_picker("hpbar")).pack(side="left", padx=5)
        self.hp_preview = tk.Label(hp_color_frame, width=10, height=1, bg=self.rgb_to_hex(self.cfg.hpbar_color.rgb))
        self.hp_preview.pack(side="left", padx=5)

        # Detection settings
        detection_frame = ttk.LabelFrame(right_frame, text="Detection Settings")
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

        # Min area settings
        area_frame = ttk.Frame(detection_frame)
        area_frame.pack(fill="x", padx=5, pady=5)

        ttk.Label(area_frame, text="Tile Min Area:").grid(row=0, column=0, sticky="w", padx=5)
        self.tile_area_var = tk.IntVar(value=self.cfg.tile_min_area)
        ttk.Spinbox(area_frame, from_=5, to=100, textvariable=self.tile_area_var, width=10).grid(row=0, column=1, padx=5)

        ttk.Label(area_frame, text="Monster Min Area:").grid(row=1, column=0, sticky="w", padx=5)
        self.monster_area_var = tk.IntVar(value=self.cfg.monster_min_area)
        ttk.Spinbox(area_frame, from_=5, to=100, textvariable=self.monster_area_var, width=10).grid(row=1, column=1, padx=5)

        ttk.Label(area_frame, text="HP Bar Min Area:").grid(row=2, column=0, sticky="w", padx=5)
        self.hpbar_area_var = tk.IntVar(value=self.cfg.hpbar_min_area)
        ttk.Spinbox(area_frame, from_=5, to=200, textvariable=self.hpbar_area_var, width=10).grid(row=2, column=1, padx=5)

        ttk.Label(area_frame, text="HP Min Pixels:").grid(row=3, column=0, sticky="w", padx=5)
        self.hpbar_pixels_var = tk.IntVar(value=self.cfg.hpbar_min_pixel_matches)
        ttk.Spinbox(area_frame, from_=50, to=500, textvariable=self.hpbar_pixels_var, width=10).grid(row=3, column=1, padx=5)

    def build_roi_tab(self, parent):
        # Main ROI frame
        main_roi_frame = ttk.Frame(parent)
        main_roi_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Search ROI
        search_roi_frame = ttk.LabelFrame(main_roi_frame, text="Search ROI (Area to search for tiles and monsters)")
        search_roi_frame.pack(fill="x", pady=(0, 10))

        self.use_search_roi_var = tk.BooleanVar(value=self.cfg.use_search_roi_only)
        ttk.Checkbutton(search_roi_frame, text="Use Search ROI Only", variable=self.use_search_roi_var).pack(anchor="w", padx=5, pady=2)
        
        search_roi_buttons = ttk.Frame(search_roi_frame)
        search_roi_buttons.pack(fill="x", padx=5, pady=5)
        ttk.Button(search_roi_buttons, text="Set Search ROI", command=lambda: self.start_roi_selection("search")).pack(side="left", padx=5)
        ttk.Button(search_roi_buttons, text="Clear Search ROI", command=lambda: self.clear_roi("search")).pack(side="left", padx=5)
        
        self.search_roi_status = tk.StringVar(value="Not set")
        ttk.Label(search_roi_frame, textvariable=self.search_roi_status).pack(anchor="w", padx=5, pady=2)

        # HP Bar ROI
        hpbar_roi_frame = ttk.LabelFrame(main_roi_frame, text="HP Bar ROI (Area to detect combat status)")
        hpbar_roi_frame.pack(fill="x", pady=(0, 10))

        self.hp_detect_var = tk.BooleanVar(value=self.cfg.hpbar_detect_enabled)
        ttk.Checkbutton(hpbar_roi_frame, text="Enable HP Detection", variable=self.hp_detect_var).pack(anchor="w", padx=5, pady=2)
        
        hpbar_roi_buttons = ttk.Frame(hpbar_roi_frame)
        hpbar_roi_buttons.pack(fill="x", padx=5, pady=5)
        ttk.Button(hpbar_roi_buttons, text="Set HP Bar ROI", command=lambda: self.start_roi_selection("hpbar")).pack(side="left", padx=5)
        ttk.Button(hpbar_roi_buttons, text="Clear HP Bar ROI", command=lambda: self.clear_roi("hpbar")).pack(side="left", padx=5)
        
        self.hpbar_roi_status = tk.StringVar(value="Not set")
        ttk.Label(hpbar_roi_frame, textvariable=self.hpbar_roi_status).pack(anchor="w", padx=5, pady=2)

        # Overlay Settings
        overlay_frame = ttk.LabelFrame(main_roi_frame, text="Overlay Settings")
        overlay_frame.pack(fill="x", pady=(0, 10))

        self.debug_var = tk.BooleanVar(value=self.cfg.debug_overlay)
        ttk.Checkbutton(overlay_frame, text="Show Debug Overlay", variable=self.debug_var, command=self.toggle_overlay).pack(anchor="w", padx=5, pady=2)
        
        overlay_mode_frame = ttk.Frame(overlay_frame)
        overlay_mode_frame.pack(fill="x", padx=5, pady=5)
        
        ttk.Label(overlay_mode_frame, text="Overlay Mode:").pack(side="left", padx=5)
        self.overlay_mode_var = tk.StringVar(value=self.cfg.overlay_mode)
        overlay_mode_combo = ttk.Combobox(overlay_mode_frame, textvariable=self.overlay_mode_var, values=["tile", "monster", "both"], state="readonly", width=10)
        overlay_mode_combo.pack(side="left", padx=5)
        overlay_mode_combo.bind("<<ComboboxSelected>>", lambda e: self.update_overlay_mode())

    def build_bot_tab(self, parent):
        # Main bot settings frame
        main_bot_frame = ttk.Frame(parent)
        main_bot_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Click settings
        click_frame = ttk.LabelFrame(main_bot_frame, text="Click Settings")
        click_frame.pack(fill="x", pady=(0, 10))

        click_settings = ttk.Frame(click_frame)
        click_settings.pack(fill="x", padx=5, pady=5)

        ttk.Label(click_settings, text="Click Delay (s):").grid(row=0, column=0, sticky="w", padx=5)
        self.click_delay_var = tk.DoubleVar(value=self.cfg.click_delay)
        ttk.Spinbox(click_settings, from_=0.01, to=0.5, increment=0.01, textvariable=self.click_delay_var, width=10).grid(row=0, column=1, padx=5)

        ttk.Label(click_settings, text="After Click Sleep (s):").grid(row=1, column=0, sticky="w", padx=5)
        self.after_click_var = tk.DoubleVar(value=self.cfg.click_after_found_sleep)
        ttk.Spinbox(click_settings, from_=0.1, to=2.0, increment=0.1, textvariable=self.after_click_var, width=10).grid(row=1, column=1, padx=5)

        ttk.Label(click_settings, text="Min Click Cooldown (s):").grid(row=2, column=0, sticky="w", padx=5)
        self.click_cooldown_var = tk.DoubleVar(value=self.cfg.min_monster_click_cooldown_s)
        ttk.Spinbox(click_settings, from_=0.1, to=2.0, increment=0.1, textvariable=self.click_cooldown_var, width=10).grid(row=2, column=1, padx=5)

        ttk.Label(click_settings, text="Min Click Distance (px):").grid(row=3, column=0, sticky="w", padx=5)
        self.click_distance_var = tk.IntVar(value=self.cfg.min_monster_click_distance_px)
        ttk.Spinbox(click_settings, from_=5, to=50, textvariable=self.click_distance_var, width=10).grid(row=3, column=1, padx=5)

        # Humanization settings
        human_frame = ttk.LabelFrame(main_bot_frame, text="Humanization Settings")
        human_frame.pack(fill="x", pady=(0, 10))

        self.humanize_var = tk.BooleanVar(value=self.cfg.humanize_on)
        ttk.Checkbutton(human_frame, text="Enable Humanization", variable=self.humanize_var).pack(anchor="w", padx=5, pady=2)

        human_settings = ttk.Frame(human_frame)
        human_settings.pack(fill="x", padx=5, pady=5)

        ttk.Label(human_settings, text="Break Every (s):").grid(row=0, column=0, sticky="w", padx=5)
        self.break_every_var = tk.DoubleVar(value=self.cfg.break_every_s)
        ttk.Spinbox(human_settings, from_=0, to=1800, increment=10, textvariable=self.break_every_var, width=10).grid(row=0, column=1, padx=5)
        ttk.Label(human_settings, text="(0 = disabled)").grid(row=0, column=2, sticky="w", padx=5)

        ttk.Label(human_settings, text="Break Duration (s):").grid(row=1, column=0, sticky="w", padx=5)
        self.break_duration_var = tk.DoubleVar(value=self.cfg.break_duration_s)
        ttk.Spinbox(human_settings, from_=1, to=60, increment=1, textvariable=self.break_duration_var, width=10).grid(row=1, column=1, padx=5)

        ttk.Label(human_settings, text="Max Runtime (s):").grid(row=2, column=0, sticky="w", padx=5)
        self.max_runtime_var = tk.DoubleVar(value=self.cfg.max_runtime_s)
        ttk.Spinbox(human_settings, from_=0, to=86400, increment=60, textvariable=self.max_runtime_var, width=10).grid(row=2, column=1, padx=5)
        ttk.Label(human_settings, text="(0 = no limit)").grid(row=2, column=2, sticky="w", padx=5)

        # Precision settings
        precision_frame = ttk.LabelFrame(main_bot_frame, text="Precision Settings")
        precision_frame.pack(fill="x", pady=(0, 10))

        self.precise_mode_var = tk.BooleanVar(value=self.cfg.use_precise_mode)
        ttk.Checkbutton(precision_frame, text="Use Precise Detection Mode", variable=self.precise_mode_var).pack(anchor="w", padx=5, pady=2)

    def build_profiles_tab(self, parent):
        # Profiles frame
        profiles_frame = ttk.Frame(parent)
        profiles_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Profile selection
        profile_select_frame = ttk.Frame(profiles_frame)
        profile_select_frame.pack(fill="x", pady=10)

        ttk.Label(profile_select_frame, text="Select Profile:").pack(side="left", padx=5)
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(profile_select_frame, textvariable=self.profile_var, values=self.list_profiles(), state="readonly", width=40)
        self.profile_combo.pack(side="left", fill="x", expand=True, padx=5)
        ttk.Button(profile_select_frame, text="Refresh", command=self.refresh_profiles).pack(side="left", padx=5)

        # Profile actions
        profile_actions = ttk.Frame(profiles_frame)
        profile_actions.pack(fill="x", pady=10)

        ttk.Button(profile_actions, text="Load Selected Profile", command=self.load_profile).pack(side="left", padx=5)
        ttk.Button(profile_actions, text="Save Current Settings", command=self.save_profile).pack(side="left", padx=5)
        ttk.Button(profile_actions, text="Delete Selected Profile", command=self.delete_profile).pack(side="left", padx=5)

        # Profile details
        profile_details = ttk.LabelFrame(profiles_frame, text="Profile Details")
        profile_details.pack(fill="both", expand=True, pady=10)

        self.profile_details_text = tk.Text(profile_details, height=10, wrap="word")
        profile_scroll = ttk.Scrollbar(profile_details, command=self.profile_details_text.yview)
        self.profile_details_text.configure(yscrollcommand=profile_scroll.set)

        self.profile_details_text.pack(side="left", fill="both", expand=True)
        profile_scroll.pack(side="right", fill="y")

        # Bind profile selection to show details
        self.profile_combo.bind("<<ComboboxSelected>>", self.show_profile_details)

    def pick_tile_color(self):
        color = colorchooser.askcolor(title="Choose Tile Color")
        if color and color[0]:
            r, g, b = map(int, color[0])
            self.cfg.tile_color.rgb = (r, g, b)
            self.tile_preview.configure(bg=self.rgb_to_hex((r, g, b)))
            self.log(f"Tile color set to: {(r, g, b)}")

    def pick_hpbar_color(self):
        color = colorchooser.askcolor(title="Choose HP Bar Color")
        if color and color[0]:
            r, g, b = map(int, color[0])
            self.cfg.hpbar_color.rgb = (r, g, b)
            self.hp_preview.configure(bg=self.rgb_to_hex((r, g, b)))
            self.log(f"HP bar color set to: {(r, g, b)}")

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
            pil_image = pil_image.resize(new_size, Image.LANCZOS)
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

    def start_roi_selection(self, roi_type):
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
            
            # Create ROI selection window
            self._roi_selection_mode = roi_type
            self._roi_selection_points = []
            self.create_roi_selection_window(display_frame, frame, bbox)
            
        except Exception as e:
            self.log(f"ROI selection error: {e}")

    def create_roi_selection_window(self, display_frame, original_frame, bbox):
        # Create new window for ROI selection
        roi_window = tk.Toplevel(self.root)
        roi_window.title(f"Select {self._roi_selection_mode.upper()} ROI - Click two corners")
        roi_window.attributes("-topmost", True)
        
        # Convert to PIL Image for tkinter
        pil_image = Image.fromarray(display_frame)
        
        # Scale image if too large
        max_size = 800
        if pil_image.width > max_size or pil_image.height > max_size:
            ratio = min(max_size/pil_image.width, max_size/pil_image.height)
            new_size = (int(pil_image.width * ratio), int(pil_image.height * ratio))
            pil_image = pil_image.resize(new_size, Image.LANCZOS)
            scale_factor = ratio
        else:
            scale_factor = 1.0
        
        # Create PhotoImage
        photo = ImageTk.PhotoImage(pil_image)
        
        # Canvas for image display
        canvas = tk.Canvas(roi_window, width=pil_image.width, height=pil_image.height)
        canvas.pack()
        canvas.create_image(0, 0, anchor=tk.NW, image=photo)
        
        # Status label
        status_label = tk.Label(roi_window, text="Click first corner of ROI")
        status_label.pack(fill=tk.X, padx=5, pady=5)
        
        # Rectangle reference
        rect_id = None
        
        # Mouse event handlers
        def on_mouse_click(event):
            nonlocal rect_id
            
            # Calculate original pixel coordinates
            orig_x = int(event.x / scale_factor)
            orig_y = int(event.y / scale_factor)
            
            if len(self._roi_selection_points) == 0:
                # First point
                self._roi_selection_points.append((orig_x, orig_y))
                status_label.config(text="Click second corner of ROI")
            elif len(self._roi_selection_points) == 1:
                # Second point
                self._roi_selection_points.append((orig_x, orig_y))
                
                # Calculate ROI
                x1, y1 = self._roi_selection_points[0]
                x2, y2 = self._roi_selection_points[1]
                
                left = min(x1, x2)
                top = min(y1, y2)
                width = abs(x2 - x1)
                height = abs(y2 - y1)
                
                # Create ROI object
                roi = ROI(
                    left=bbox["left"] + left,
                    top=bbox["top"] + top,
                    width=width,
                    height=height
                )
                
                # Set ROI based on type
                if self._roi_selection_mode == "search":
                    self.cfg.search_roi = roi
                    self.search_roi_status.set(f"Set: ({roi.left}, {roi.top}, {roi.width}x{roi.height})")
                elif self._roi_selection_mode == "hpbar":
                    self.cfg.hpbar_roi = roi
                    self.hpbar_roi_status.set(f"Set: ({roi.left}, {roi.top}, {roi.width}x{roi.height})")
                
                self.log(f"{self._roi_selection_mode.upper()} ROI set to: ({roi.left}, {roi.top}, {roi.width}x{roi.height})")
                roi_window.destroy()
        
        def on_mouse_move(event):
            nonlocal rect_id
            
            # Calculate original pixel coordinates
            orig_x = int(event.x / scale_factor)
            orig_y = int(event.y / scale_factor)
            
            if len(self._roi_selection_points) == 1:
                # Draw rectangle from first point to current mouse position
                x1, y1 = self._roi_selection_points[0]
                x1_scaled = x1 * scale_factor
                y1_scaled = y1 * scale_factor
                
                # Delete previous rectangle if exists
                if rect_id is not None:
                    canvas.delete(rect_id)
                
                # Draw new rectangle
                rect_id = canvas.create_rectangle(
                    x1_scaled, y1_scaled, event.x, event.y,
                    outline="red", width=2
                )
        
        # Bind events
        canvas.bind("<Button-1>", on_mouse_click)
        canvas.bind("<Motion>", on_mouse_move)
        
        # Keep reference to photo to prevent garbage collection
        canvas.image = photo

    def clear_roi(self, roi_type):
        if roi_type == "search":
            self.cfg.search_roi = None
            self.search_roi_status.set("Not set")
        elif roi_type == "hpbar":
            self.cfg.hpbar_roi = None
            self.hpbar_roi_status.set("Not set")
        
        self.log(f"{roi_type.upper()} ROI cleared")

    def update_overlay_mode(self):
        self.cfg.overlay_mode = self.overlay_mode_var.get()
        if self.overlay_win:
            self.overlay_win.draw()

    def toggle_overlay(self):
        self.debug_var.set(not self.debug_var.get())
        self.cfg.debug_overlay = self.debug_var.get()
        
        if self.cfg.debug_overlay:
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

    def list_profiles(self):
        try:
            files = [f for f in os.listdir(self.profiles_dir) if f.endswith('.json')]
            return files
        except:
            return []

    def refresh_profiles(self):
        try:
            profiles = self.list_profiles()
            self.profile_combo['values'] = profiles
            self.log("Profile list refreshed")
        except Exception as e:
            self.log(f"Error refreshing profiles: {e}")

    def show_profile_details(self, event=None):
        profile_name = self.profile_var.get()
        if not profile_name:
            return
        
        try:
            profile_path = os.path.join(self.profiles_dir, profile_name)
            with open(profile_path, 'r') as f:
                data = json.load(f)
            
            # Clear previous details
            self.profile_details_text.delete(1.0, tk.END)
            
            # Format and display profile details
            details = f"Profile: {profile_name}\n\n"
            
            if 'window_title' in data:
                details += f"Window Title: {data['window_title']}\n\n"
            
            if 'tile_color' in data:
                tile = data['tile_color']
                details += f"Tile Color: RGB{tile['rgb']}\n"
            
            if 'monster_colors' in data:
                details += f"\nMonster Colors ({len(data['monster_colors'])}):\n"
                for i, color in enumerate(data['monster_colors']):
                    details += f"  {i+1}: RGB{color['rgb']}\n"
            
            if 'search_step' in data:
                details += f"\nSearch Step: {data['search_step']}\n"
            
            if 'around_tile_radius' in data:
                details += f"Monster Radius: {data['around_tile_radius']}\n"
            
            if 'scan_interval' in data:
                details += f"Scan Interval: {data['scan_interval']}\n"
            
            self.profile_details_text.insert(tk.END, details)
        except Exception as e:
            self.log(f"Error showing profile details: {e}")
            self.profile_details_text.delete(1.0, tk.END)
            self.profile_details_text.insert(tk.END, f"Error loading profile: {e}")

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
                
                # Update tolerance spinboxes
                self.rgb_tol_var.set(tile_data['tol_rgb'])
                self.hue_tol_var.set(tile_data['tol_h'])
                self.sv_tol_var.set(tile_data['tol_s'])
            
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
            
            # Load ROI settings if available
            if 'search_roi' in data and data['search_roi']:
                roi_data = data['search_roi']
                self.cfg.search_roi = ROI(
                    left=roi_data['left'],
                    top=roi_data['top'],
                    width=roi_data['width'],
                    height=roi_data['height']
                )
                self.search_roi_status.set(f"Set: ({roi_data['left']}, {roi_data['top']}, {roi_data['width']}x{roi_data['height']})")
            
            if 'hpbar_roi' in data and data['hpbar_roi']:
                roi_data = data['hpbar_roi']
                self.cfg.hpbar_roi = ROI(
                    left=roi_data['left'],
                    top=roi_data['top'],
                    width=roi_data['width'],
                    height=roi_data['height']
                )
                self.hpbar_roi_status.set(f"Set: ({roi_data['left']}, {roi_data['top']}, {roi_data['width']}x{roi_data['height']})")
            
            # Load humanization settings if available
            if 'humanize_on' in data:
                self.cfg.humanize_on = data['humanize_on']
                self.humanize_var.set(data['humanize_on'])
            
            if 'break_every_s' in data:
                self.cfg.break_every_s = data['break_every_s']
                self.break_every_var.set(data['break_every_s'])
            
            if 'break_duration_s' in data:
                self.cfg.break_duration_s = data['break_duration_s']
                self.break_duration_var.set(data['break_duration_s'])
            
            if 'max_runtime_s' in data:
                self.cfg.max_runtime_s = data['max_runtime_s']
                self.max_runtime_var.set(data['max_runtime_s'])
            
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
                'scan_interval': self.cfg.scan_interval,
                'use_precise_mode': self.cfg.use_precise_mode,
                'humanize_on': self.cfg.humanize_on,
                'break_every_s': self.cfg.break_every_s,
                'break_duration_s': self.cfg.break_duration_s,
                'max_runtime_s': self.cfg.max_runtime_s,
                'min_monster_click_cooldown_s': self.cfg.min_monster_click_cooldown_s,
                'min_monster_click_distance_px': self.cfg.min_monster_click_distance_px
            }
            
            # Add ROI settings if available
            if self.cfg.search_roi:
                profile_data['search_roi'] = {
                    'left': self.cfg.search_roi.left,
                    'top': self.cfg.search_roi.top,
                    'width': self.cfg.search_roi.width,
                    'height': self.cfg.search_roi.height
                }
            
            if self.cfg.hpbar_roi:
                profile_data['hpbar_roi'] = {
                    'left': self.cfg.hpbar_roi.left,
                    'top': self.cfg.hpbar_roi.top,
                    'width': self.cfg.hpbar_roi.width,
                    'height': self.cfg.hpbar_roi.height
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

    def delete_profile(self):
        profile_name = self.profile_var.get()
        if not profile_name:
            messagebox.showwarning("No Profile", "Please select a profile to delete")
            return
        
        confirm = messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete profile '{profile_name}'?")
        if not confirm:
            return
        
        try:
            profile_path = os.path.join(self.profiles_dir, profile_name)
            os.remove(profile_path)
            self.log(f"Profile deleted: {profile_name}")
            self.refresh_profiles()
        except Exception as e:
            self.log(f"Error deleting profile: {e}")
            messagebox.showerror("Delete Error", f"Failed to delete profile: {e}")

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
        
        # Detection settings
        self.cfg.search_step = self.step_var.get()
        self.cfg.around_tile_radius = self.radius_var.get()
        self.cfg.scan_interval = self.interval_var.get()
        self.cfg.tile_min_area = self.tile_area_var.get()
        self.cfg.monster_min_area = self.monster_area_var.get()
        self.cfg.hpbar_min_area = self.hpbar_area_var.get()
        self.cfg.hpbar_min_pixel_matches = self.hpbar_pixels_var.get()
        
        # ROI settings
        self.cfg.use_search_roi_only = self.use_search_roi_var.get()
        self.cfg.hpbar_detect_enabled = self.hp_detect_var.get()
        
        # Overlay settings
        self.cfg.debug_overlay = self.debug_var.get()
        self.cfg.overlay_mode = self.overlay_mode_var.get()
        
        # Click settings
        self.cfg.click_delay = self.click_delay_var.get()
        self.cfg.click_after_found_sleep = self.after_click_var.get()
        self.cfg.min_monster_click_cooldown_s = self.click_cooldown_var.get()
        self.cfg.min_monster_click_distance_px = self.click_distance_var.get()
        
        # Humanization settings
        self.cfg.humanize_on = self.humanize_var.get()
        self.cfg.break_every_s = self.break_every_var.get()
        self.cfg.break_duration_s = self.break_duration_var.get()
        self.cfg.max_runtime_s = self.max_runtime_var.get()
        
        # Precision settings
        self.cfg.use_precise_mode = self.precise_mode_var.get()

    def test_detection(self):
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
            
            # Create test window
            test_window = tk.Toplevel(self.root)
            test_window.title("Detection Test")
            test_window.attributes("-topmost", True)
            
            # Create notebook for test results
            test_notebook = ttk.Notebook(test_window)
            test_notebook.pack(fill="both", expand=True)
            
            # Tab for original image
            orig_tab = ttk.Frame(test_notebook)
            test_notebook.add(orig_tab, text="Original")
            
            # Tab for tile detection
            tile_tab = ttk.Frame(test_notebook)
            test_notebook.add(tile_tab, text="Tile Detection")
            
            # Tab for monster detection
            monster_tab = ttk.Frame(test_notebook)
            test_notebook.add(monster_tab, text="Monster Detection")
            
            # Tab for HP bar detection
            hp_tab = ttk.Frame(test_notebook)
            test_notebook.add(hp_tab, text="HP Bar Detection")
            
            # Display original image
            self.display_image(orig_tab, frame, "Original Image")
            
            # Test tile detection
            self.test_tile_detection(tile_tab, frame, bbox)
            
            # Test monster detection
            self.test_monster_detection(monster_tab, frame, bbox)
            
            # Test HP bar detection
            self.test_hpbar_detection(hp_tab, frame, bbox)
            
        except Exception as e:
            self.log(f"Detection test error: {e}")

    def display_image(self, parent, image, title=None):
        # Convert BGR to RGB for display
        if len(image.shape) == 3 and image.shape[2] == 3:
            display_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        else:
            display_image = image
        
        # Convert to PIL Image
        pil_image = Image.fromarray(display_image)
        
        # Scale image if too large
        max_size = 600
        if pil_image.width > max_size or pil_image.height > max_size:
            ratio = min(max_size/pil_image.width, max_size/pil_image.height)
            new_size = (int(pil_image.width * ratio), int(pil_image.height * ratio))
            pil_image = pil_image.resize(new_size, Image.LANCZOS)
        
        # Create PhotoImage
        photo = ImageTk.PhotoImage(pil_image)
        
        # Create frame for image and info
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Add title if provided
        if title:
            ttk.Label(frame, text=title).pack(pady=(0, 5))
        
        # Display image
        label = ttk.Label(frame, image=photo)
        label.pack()
        
        # Keep reference to photo to prevent garbage collection
        label.image = photo
        
        return frame

    def test_tile_detection(self, parent, frame, bbox):
        try:
            # Import necessary functions
            import cv2
            import numpy as np
            from rspsbot.utils.colors import build_mask
            
            # Create a copy of the frame for visualization
            vis_frame = frame.copy()
            
            # Detect tiles
            mask, contours = build_mask(
                frame,
                self.cfg.tile_color,
                self.cfg.search_step,
                self.cfg.use_precise_mode,
                self.cfg.tile_min_area
            )
            
            # Draw contours on visualization frame
            if contours:
                cv2.drawContours(vis_frame, contours, -1, (0, 255, 255), 2)
                
                # Draw centers
                for cnt in contours:
                    M = cv2.moments(cnt)
                    if M["m00"] > 0:
                        cx = int(M["m10"] / M["m00"])
                        cy = int(M["m01"] / M["m00"])
                        cv2.circle(vis_frame, (cx, cy), 5, (0, 0, 255), -1)
            
            # Display results
            self.display_image(parent, vis_frame, f"Tile Detection: {len(contours) if contours else 0} tiles found")
            
            # Display mask
            if mask is not None:
                # Convert mask to BGR for visualization
                mask_vis = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)
                self.display_image(parent, mask_vis, "Tile Detection Mask")
            
            # Show detection info
            info_frame = ttk.Frame(parent)
            info_frame.pack(fill="x", padx=10, pady=10)
            
            ttk.Label(info_frame, text=f"Tile Color: RGB{self.cfg.tile_color.rgb}").pack(anchor="w")
            ttk.Label(info_frame, text=f"RGB Tolerance: {self.cfg.tile_color.tol_rgb}").pack(anchor="w")
            ttk.Label(info_frame, text=f"Hue Tolerance: {self.cfg.tile_color.tol_h}").pack(anchor="w")
            ttk.Label(info_frame, text=f"SV Tolerance: {self.cfg.tile_color.tol_s}").pack(anchor="w")
            ttk.Label(info_frame, text=f"Tiles Found: {len(contours) if contours else 0}").pack(anchor="w")
            
            self.log(f"Tile detection test: {len(contours) if contours else 0} tiles found")
            
        except Exception as e:
            self.log(f"Tile detection test error: {e}")
            ttk.Label(parent, text=f"Error: {e}").pack(padx=10, pady=10)

    def test_monster_detection(self, parent, frame, bbox):
        try:
            # Import necessary functions
            import cv2
            import numpy as np
            from rspsbot.utils.colors_multi import build_mask_multi
            
            # Create a copy of the frame for visualization
            vis_frame = frame.copy()
            
            # Detect monsters
            mask, contours = build_mask_multi(
                frame,
                self.cfg.monster_colors,
                step=max(1, self.cfg.search_step // 2),
                precise=True,
                min_area=self.cfg.monster_min_area
            )
            
            # Draw contours on visualization frame
            if contours:
                cv2.drawContours(vis_frame, contours, -1, (0, 255, 0), 2)
                
                # Draw centers
                for cnt in contours:
                    M = cv2.moments(cnt)
                    if M["m00"] > 0:
                        cx = int(M["m10"] / M["m00"])
                        cy = int(M["m01"] / M["m00"])
                        cv2.circle(vis_frame, (cx, cy), 5, (255, 0, 0), -1)
            
            # Display results
            self.display_image(parent, vis_frame, f"Monster Detection: {len(contours) if contours else 0} monsters found")
            
            # Display mask
            if mask is not None:
                # Convert mask to BGR for visualization
                mask_vis = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)
                self.display_image(parent, mask_vis, "Monster Detection Mask")
            
            # Show detection info
            info_frame = ttk.Frame(parent)
            info_frame.pack(fill="x", padx=10, pady=10)
            
            ttk.Label(info_frame, text=f"Monster Colors: {len(self.cfg.monster_colors)}").pack(anchor="w")
            for i, color in enumerate(self.cfg.monster_colors):
                ttk.Label(info_frame, text=f"  Color {i+1}: RGB{color.rgb}").pack(anchor="w")
            
            ttk.Label(info_frame, text=f"RGB Tolerance: {self.rgb_tol_var.get()}").pack(anchor="w")
            ttk.Label(info_frame, text=f"Monsters Found: {len(contours) if contours else 0}").pack(anchor="w")
            
            self.log(f"Monster detection test: {len(contours) if contours else 0} monsters found")
            
        except Exception as e:
            self.log(f"Monster detection test error: {e}")
            ttk.Label(parent, text=f"Error: {e}").pack(padx=10, pady=10)

    def test_hpbar_detection(self, parent, frame, bbox):
        try:
            # Import necessary functions
            import cv2
            import numpy as np
            from rspsbot.utils.colors import build_mask
            
            # Check if HP bar ROI is set
            if not self.cfg.hpbar_roi:
                ttk.Label(parent, text="HP Bar ROI not set. Please set HP Bar ROI first.").pack(padx=10, pady=10)
                return
            
            # Get HP bar ROI
            roi = self.cfg.hpbar_roi
            hp_roi = {"left": roi.left, "top": roi.top, "width": roi.width, "height": roi.height}
            
            # Capture HP bar region
            hp_frame = self.bot.cap.capture(hp_roi)
            
            # Create a copy of the frame for visualization
            vis_frame = hp_frame.copy()
            
            # Detect HP bar
            mask, contours = build_mask(
                hp_frame,
                self.cfg.hpbar_color,
                step=1,
                precise=True,
                min_area=self.cfg.hpbar_min_area
            )
            
            # Count matching pixels
            match_count = int((mask > 0).sum()) if mask is not None else 0
            
            # Determine if HP bar is present
            present = bool(contours) or (match_count >= self.cfg.hpbar_min_pixel_matches)
            
            # Draw contours on visualization frame
            if contours:
                cv2.drawContours(vis_frame, contours, -1, (0, 255, 0), 2)
            
            # Display results
            self.display_image(parent, vis_frame, f"HP Bar Detection: {'Present' if present else 'Not Present'}")
            
            # Display mask
            if mask is not None:
                # Convert mask to BGR for visualization
                mask_vis = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)
                self.display_image(parent, mask_vis, "HP Bar Detection Mask")
            
            # Show detection info
            info_frame = ttk.Frame(parent)
            info_frame.pack(fill="x", padx=10, pady=10)
            
            ttk.Label(info_frame, text=f"HP Bar Color: RGB{self.cfg.hpbar_color.rgb}").pack(anchor="w")
            ttk.Label(info_frame, text=f"RGB Tolerance: {self.cfg.hpbar_color.tol_rgb}").pack(anchor="w")
            ttk.Label(info_frame, text=f"Matching Pixels: {match_count}").pack(anchor="w")
            ttk.Label(info_frame, text=f"Min Pixel Threshold: {self.cfg.hpbar_min_pixel_matches}").pack(anchor="w")
            ttk.Label(info_frame, text=f"Contours Found: {len(contours) if contours else 0}").pack(anchor="w")
            ttk.Label(info_frame, text=f"HP Bar Detected: {'Yes' if present else 'No'}").pack(anchor="w")
            
            self.log(f"HP bar detection test: {'Present' if present else 'Not Present'} (Pixels: {match_count}, Contours: {len(contours) if contours else 0})")
            
        except Exception as e:
            self.log(f"HP bar detection test error: {e}")
            ttk.Label(parent, text=f"Error: {e}").pack(padx=10, pady=10)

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
            self.status_var.set("Bot running")
        except Exception as e:
            self.log(f"Error starting bot: {e}")
            messagebox.showerror("Start Error", f"Failed to start bot: {e}")

    def on_stop(self):
        try:
            self.bot.stop()
            self.log("Bot stopped")
            self.status_var.set("Bot stopped")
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
                self.status_var.set("Bot running")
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
        except Exception:
            self.status_var.set("Status Unknown")

    def schedule_status_refresh(self):
        self.update_status()
        self._status_after_id = self.root.after(500, self.schedule_status_refresh)

def main(use_mock=False):
    root = tk.Tk()
    app = EnhancedBotGUI(root, use_mock=use_mock)
    root.mainloop()

if __name__ == "__main__":
    main(use_mock=True)  # Use mock=True for testing without actual bot functionality