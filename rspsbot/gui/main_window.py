import os
import json
import time
import sys
import subprocess
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox, simpledialog
from typing import Optional, List
from PIL import Image, ImageTk
import cv2
from datetime import datetime

from ..core.config import BotConfig, ROI, ColorSpec
from ..core.bot import RSPSBot
from .overlay import OverlayWindow


class BotGUI:
    def __init__(self, root):
        self.root = root
        self.cfg = BotConfig()
        self.bot = RSPSBot(self.cfg)
        # Route bot logs to GUI log panel
        try:
            self.bot.log_callback = self.log
        except Exception:
            pass
        self.overlay_win: Optional[OverlayWindow] = None

        # Profiles dir
        self.profiles_dir = os.path.join(os.getcwd(), "profiles")
        os.makedirs(self.profiles_dir, exist_ok=True)

        # Window setup
        self.root.title("RSPS Color Bot")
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
        # Tabs: Controls + Logs
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True)

        main_frame = ttk.Frame(notebook)
        logs_tab = ttk.Frame(notebook)
        notebook.add(main_frame, text="Controls")
        notebook.add(logs_tab, text="Logs")

        # Window title section
        title_frame = ttk.LabelFrame(main_frame, text="Window Settings")
        title_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(title_frame, text="Window Title:").pack(side="left", padx=5)
        self.title_var = tk.StringVar(value=self.cfg.window_title)
        ttk.Entry(title_frame, textvariable=self.title_var, width=40).pack(side="left", padx=5)
        ttk.Button(title_frame, text="Focus Window", command=self.on_focus).pack(side="left", padx=5)
        ttk.Button(title_frame, text="Test Monster Detectie", command=self.on_test_monster_dump).pack(side="left", padx=5)
        ttk.Button(title_frame, text="Detect Test (tile+monster)", command=self.on_detect_test_once).pack(side="left", padx=5)
        ttk.Button(title_frame, text="Run Quick Debug", command=self.on_run_quick_debug).pack(side="left", padx=5)
        ttk.Button(title_frame, text="Advanced Monster", command=self.open_advanced_monster).pack(side="left", padx=5)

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
        ttk.Label(other_frame, text="Monster Scan Step:").grid(row=3, column=0, sticky="w", padx=5)
        self.mon_scan_step_var = tk.IntVar(value=self.cfg.monster_scan_step)
        ttk.Spinbox(other_frame, from_=1, to=5, textvariable=self.mon_scan_step_var, width=10).grid(row=3, column=1, padx=5)

        # Strength sliders
        tile_strength_frame = ttk.Frame(colors_frame)
        tile_strength_frame.pack(fill="x", padx=5, pady=2)
        ttk.Label(tile_strength_frame, text="Tile Detectie Sterkte:").pack(side="left")
        try:
            t_init = max(
                min(int(self.cfg.tile_color.tol_rgb / 0.5), 100),
                min(int(self.cfg.tile_color.tol_h / 0.2), 100),
                min(int(self.cfg.tile_color.tol_s), 100),
                min(int(self.cfg.tile_color.tol_v), 100),
            )
        except Exception:
            t_init = 50
        self.detect_strength_tile_var = tk.IntVar(value=max(0, min(100, t_init)))
        ttk.Scale(tile_strength_frame, from_=0, to=100, orient=tk.HORIZONTAL, variable=self.detect_strength_tile_var, length=220).pack(side="left", padx=8)
        ttk.Label(tile_strength_frame, textvariable=self.detect_strength_tile_var, width=3).pack(side="left")

        mon_strength_frame = ttk.Frame(monster_frame)
        mon_strength_frame.pack(fill="x", padx=5, pady=2)
        ttk.Label(mon_strength_frame, text="Monster Detectie Sterkte:").pack(side="left")
        try:
            def derive_strength_from_specs(specs: List[ColorSpec]):
                if not specs:
                    return 50
                vals = []
                for s in specs:
                    vals.append(max(
                        min(int(s.tol_rgb / 0.5), 100),
                        min(int(s.tol_h / 0.2), 100),
                        min(int(s.tol_s), 100),
                        min(int(s.tol_v), 100),
                    ))
                return max(vals)
            m_init = derive_strength_from_specs(self.cfg.monster_colors)
        except Exception:
            m_init = 50
        self.detect_strength_monster_var = tk.IntVar(value=max(0, min(100, m_init)))
        ttk.Scale(mon_strength_frame, from_=0, to=100, orient=tk.HORIZONTAL, variable=self.detect_strength_monster_var, length=220).pack(side="left", padx=8)
        ttk.Label(mon_strength_frame, textvariable=self.detect_strength_monster_var, width=3).pack(side="left")

        # Right side sections
        roi_frame = ttk.LabelFrame(right_frame, text="ROI Settings (1 ROI)")
        roi_frame.pack(fill="x", pady=(0, 10))
        ttk.Label(roi_frame, text="Deze ROI is de enige scan-zone voor tiles en monsters.").pack(anchor="w", padx=5, pady=2)
        ttk.Button(roi_frame, text="Set ROI", command=self.set_search_roi).pack(anchor="w", padx=5, pady=2)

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
        hp_strength_frame = ttk.Frame(hp_frame)
        hp_strength_frame.pack(fill="x", padx=5, pady=2)
        ttk.Label(hp_strength_frame, text="HP Detectie Sterkte:").pack(side="left")
        try:
            h_init = max(
                min(int(self.cfg.hpbar_color.tol_rgb / 0.5), 100),
                min(int(self.cfg.hpbar_color.tol_h / 0.2), 100),
                min(int(self.cfg.hpbar_color.tol_s), 100),
                min(int(self.cfg.hpbar_color.tol_v), 100),
            )
        except Exception:
            h_init = 50
        self.detect_strength_hp_var = tk.IntVar(value=max(0, min(100, h_init)))
        ttk.Scale(hp_strength_frame, from_=0, to=100, orient=tk.HORIZONTAL, variable=self.detect_strength_hp_var, length=220).pack(side="left", padx=8)
        ttk.Label(hp_strength_frame, textvariable=self.detect_strength_hp_var, width=3).pack(side="left")

        overlay_frame = ttk.LabelFrame(right_frame, text="Overlay")
        overlay_frame.pack(fill="x", pady=(0, 10))
        self.debug_var = tk.BooleanVar(value=self.cfg.debug_overlay)
        ttk.Checkbutton(overlay_frame, text="Show Debug Overlay", variable=self.debug_var, command=self.toggle_overlay).pack(anchor="w", padx=5, pady=2)
        ttk.Label(overlay_frame, text="Overlay Mode:").pack(anchor="w", padx=5)
        self.overlay_mode_var = tk.StringVar(value=self.cfg.overlay_mode)
        ttk.Combobox(overlay_frame, textvariable=self.overlay_mode_var, values=["tile","monster","both"], state="readonly", width=12).pack(anchor="w", padx=15, pady=2)
        self.qd_set_rois_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(overlay_frame, text="Quick Debug: Prompt ROIs", variable=self.qd_set_rois_var).pack(anchor="w", padx=5, pady=2)

        mon_extra = ttk.LabelFrame(right_frame, text="Monster extras")
        mon_extra.pack(fill="x", pady=(0, 10))
        self.mon_full_fallback_var = tk.BooleanVar(value=self.cfg.enable_monster_full_fallback)
        ttk.Checkbutton(mon_extra, text="Extra kans: hele scherm checken (fallback)", variable=self.mon_full_fallback_var).pack(anchor="w", padx=5, pady=2)
        self.save_snaps_var = tk.BooleanVar(value=self.cfg.debug_save_snapshots)
        ttk.Checkbutton(mon_extra, text="Bewaar debug snapshots (outputs)", variable=self.save_snaps_var).pack(anchor="w", padx=5, pady=2)

        click_frame = ttk.LabelFrame(right_frame, text="Click Settings")
        click_frame.pack(fill="x", pady=(0, 10))
        ttk.Label(click_frame, text="Wacht na combat (s):").pack(anchor="w", padx=5)
        init_wait = max(self.cfg.post_combat_delay_min_s, self.cfg.post_combat_delay_max_s)
        self.post_combat_wait_var = tk.DoubleVar(value=init_wait)
        ttk.Spinbox(click_frame, from_=0.0, to=10.0, increment=0.1, textvariable=self.post_combat_wait_var, width=10).pack(anchor="w", padx=15, pady=2)

        human_frame = ttk.LabelFrame(right_frame, text="Humanization & Limits")
        human_frame.pack(fill="x", pady=(0, 10))
        self.humanize_var = tk.BooleanVar(value=self.cfg.humanize_on)
        ttk.Checkbutton(human_frame, text="Enable Humanization", variable=self.humanize_var).pack(anchor="w", padx=5, pady=2)
        ttk.Label(human_frame, text="Break Every (s):").pack(anchor="w", padx=5)
        self.break_every_var = tk.DoubleVar(value=self.cfg.break_every_s)
        ttk.Spinbox(human_frame, from_=0, to=3600, increment=5, textvariable=self.break_every_var, width=10).pack(anchor="w", padx=15, pady=2)
        ttk.Label(human_frame, text="Break Duration (s):").pack(anchor="w", padx=5)
        self.break_dur_var = tk.DoubleVar(value=self.cfg.break_duration_s)
        ttk.Spinbox(human_frame, from_=0, to=120, increment=1, textvariable=self.break_dur_var, width=10).pack(anchor="w", padx=15, pady=2)
        ttk.Label(human_frame, text="Max Runtime (s):").pack(anchor="w", padx=5)
        self.max_runtime_var = tk.DoubleVar(value=self.cfg.max_runtime_s)
        ttk.Spinbox(human_frame, from_=0, to=86400, increment=60, textvariable=self.max_runtime_var, width=12).pack(anchor="w", padx=15, pady=2)

        prec_frame = ttk.LabelFrame(right_frame, text="Precision")
        prec_frame.pack(fill="x", pady=(0, 10))
        self.precise_mode_var = tk.BooleanVar(value=self.cfg.use_precise_mode)
        ttk.Checkbutton(prec_frame, text="Use Precise Detection Mode", variable=self.precise_mode_var).pack(anchor="w", padx=5, pady=2)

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

        # Status (Logs moved to Logs tab)
        status_frame = ttk.LabelFrame(main_frame, text="Status")
        status_frame.pack(fill="x", pady=(10, 0))
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(status_frame, textvariable=self.status_var).pack(anchor="w", padx=5, pady=2)

        # Logs tab content
        log_frame = ttk.Frame(logs_tab)
        log_frame.pack(fill="both", expand=True, padx=8, pady=8)
        self.log_text = tk.Text(log_frame, height=20, wrap="word")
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

    def refresh_monster_listbox(self):
        """Refresh the monster colors listbox from current config."""
        if not hasattr(self, 'monster_listbox'):
            return
        self.monster_listbox.delete(0, tk.END)
        for idx, cs in enumerate(self.cfg.monster_colors):
            try:
                rgb = tuple(cs.rgb)
            except Exception:
                rgb = (0, 0, 0)
            self.monster_listbox.insert(tk.END, f"{idx+1}. {rgb}")

    def add_monster_color(self):
        """Prompt a color dialog and add to monster colors."""
        color = colorchooser.askcolor(title="Choose Monster Color")
        if color and color[0]:
            r, g, b = map(int, color[0])
            self.cfg.monster_colors.append(ColorSpec((r, g, b)))
            self.refresh_monster_listbox()
            self.log(f"Monster color added: {(r, g, b)}")

    def remove_monster_color(self):
        """Remove selected colors from the monster list."""
        if not hasattr(self, 'monster_listbox'):
            return
        sel = list(self.monster_listbox.curselection())
        if not sel:
            return
        # Remove from end to start to keep indices valid
        for i in sorted(sel, reverse=True):
            try:
                del self.cfg.monster_colors[i]
            except Exception:
                pass
        self.refresh_monster_listbox()
        self.log("Selected monster colors removed")

    def load_profile(self):
        """Load a profile from disk and update config + UI."""
        profile_name = self.profile_var.get()
        if not profile_name:
            messagebox.showwarning("Load Profile", "Selecteer een profiel om te laden")
            return

        path = os.path.join(self.profiles_dir, profile_name)
        if not os.path.exists(path):
            messagebox.showerror("Load Error", f"Profile niet gevonden: {profile_name}")
            return

        try:
            with open(path, 'r') as f:
                data = json.load(f)

            # Window title
            self.cfg.window_title = data.get('window_title', self.cfg.window_title)
            if hasattr(self, 'title_var'):
                self.title_var.set(self.cfg.window_title)

            # Tile color
            t = data.get('tile_color', {})
            if 'rgb' in t:
                self.cfg.tile_color.rgb = tuple(t['rgb'])
            self.cfg.tile_color.tol_rgb = t.get('tol_rgb', self.cfg.tile_color.tol_rgb)
            self.cfg.tile_color.tol_h = t.get('tol_h', self.cfg.tile_color.tol_h)
            self.cfg.tile_color.tol_s = t.get('tol_s', self.cfg.tile_color.tol_s)
            self.cfg.tile_color.tol_v = t.get('tol_v', self.cfg.tile_color.tol_v)
            if hasattr(self, 'tile_preview'):
                self.tile_preview.configure(bg=self.rgb_to_hex(self.cfg.tile_color.rgb))

            # Monster colors
            self.cfg.monster_colors.clear()
            for m in data.get('monster_colors', []):
                cs = ColorSpec(tuple(m.get('rgb', (0, 0, 0))))
                cs.tol_rgb = m.get('tol_rgb', cs.tol_rgb)
                cs.tol_h = m.get('tol_h', cs.tol_h)
                cs.tol_s = m.get('tol_s', cs.tol_s)
                cs.tol_v = m.get('tol_v', cs.tol_v)
                self.cfg.monster_colors.append(cs)
            self.refresh_monster_listbox()

            # General detection params
            self.cfg.search_step = data.get('search_step', self.cfg.search_step)
            self.cfg.around_tile_radius = data.get('around_tile_radius', self.cfg.around_tile_radius)
            self.cfg.scan_interval = data.get('scan_interval', self.cfg.scan_interval)
            self.cfg.monster_scan_step = data.get('monster_scan_step', self.cfg.monster_scan_step)
            # Advanced monster tuning
            self.cfg.monster_morph_open_iters = data.get('monster_morph_open_iters', self.cfg.monster_morph_open_iters)
            self.cfg.monster_morph_close_iters = data.get('monster_morph_close_iters', self.cfg.monster_morph_close_iters)
            self.cfg.monster_sat_min = data.get('monster_sat_min', self.cfg.monster_sat_min)
            self.cfg.monster_val_min = data.get('monster_val_min', self.cfg.monster_val_min)
            self.cfg.monster_exclude_tile_color = data.get('monster_exclude_tile_color', self.cfg.monster_exclude_tile_color)
            self.cfg.monster_exclude_tile_dilate = data.get('monster_exclude_tile_dilate', self.cfg.monster_exclude_tile_dilate)
            self.cfg.monster_use_lab_assist = data.get('monster_use_lab_assist', self.cfg.monster_use_lab_assist)
            self.cfg.monster_lab_tolerance = data.get('monster_lab_tolerance', self.cfg.monster_lab_tolerance)
            if hasattr(self, 'step_var'):
                self.step_var.set(self.cfg.search_step)
            if hasattr(self, 'radius_var'):
                self.radius_var.set(self.cfg.around_tile_radius)
            if hasattr(self, 'interval_var'):
                self.interval_var.set(self.cfg.scan_interval)
            if hasattr(self, 'mon_scan_step_var'):
                self.mon_scan_step_var.set(self.cfg.monster_scan_step)

            # Areas (optional, kept for compat)
            self.cfg.tile_min_area = data.get('tile_min_area', self.cfg.tile_min_area)
            self.cfg.monster_min_area = data.get('monster_min_area', self.cfg.monster_min_area)

            # ROI
            sr = data.get('search_roi')
            if sr:
                self.cfg.search_roi = ROI(sr['left'], sr['top'], sr['width'], sr['height'])
            hr = data.get('hpbar_roi')
            if hr:
                self.cfg.hpbar_roi = ROI(hr['left'], hr['top'], hr['width'], hr['height'])

            # HP
            self.cfg.hpbar_detect_enabled = data.get('hpbar_detect_enabled', self.cfg.hpbar_detect_enabled)
            if hasattr(self, 'hp_detect_var'):
                self.hp_detect_var.set(self.cfg.hpbar_detect_enabled)
            h = data.get('hpbar_color', {})
            if 'rgb' in h:
                self.cfg.hpbar_color.rgb = tuple(h['rgb'])
            self.cfg.hpbar_color.tol_rgb = h.get('tol_rgb', self.cfg.hpbar_color.tol_rgb)
            self.cfg.hpbar_color.tol_h = h.get('tol_h', self.cfg.hpbar_color.tol_h)
            self.cfg.hpbar_color.tol_s = h.get('tol_s', self.cfg.hpbar_color.tol_s)
            self.cfg.hpbar_color.tol_v = h.get('tol_v', self.cfg.hpbar_color.tol_v)
            if hasattr(self, 'hp_preview'):
                self.hp_preview.configure(bg=self.rgb_to_hex(self.cfg.hpbar_color.rgb))

            # Overlay & debug
            self.cfg.debug_overlay = data.get('debug_overlay', self.cfg.debug_overlay)
            self.cfg.overlay_mode = data.get('overlay_mode', self.cfg.overlay_mode)
            self.cfg.enable_monster_full_fallback = data.get('enable_monster_full_fallback', self.cfg.enable_monster_full_fallback)
            self.cfg.debug_save_snapshots = data.get('debug_save_snapshots', self.cfg.debug_save_snapshots)
            if hasattr(self, 'debug_var'):
                self.debug_var.set(self.cfg.debug_overlay)
            if hasattr(self, 'overlay_mode_var'):
                self.overlay_mode_var.set(self.cfg.overlay_mode)
            if hasattr(self, 'mon_full_fallback_var'):
                self.mon_full_fallback_var.set(self.cfg.enable_monster_full_fallback)
            if hasattr(self, 'save_snaps_var'):
                self.save_snaps_var.set(self.cfg.debug_save_snapshots)

            # Post-combat wait (single value ui)
            self.cfg.post_combat_delay_min_s = data.get('post_combat_delay_min_s', self.cfg.post_combat_delay_min_s)
            self.cfg.post_combat_delay_max_s = data.get('post_combat_delay_max_s', self.cfg.post_combat_delay_max_s)
            if hasattr(self, 'post_combat_wait_var'):
                self.post_combat_wait_var.set(max(self.cfg.post_combat_delay_min_s, self.cfg.post_combat_delay_max_s))

            # Humanization & limits
            self.cfg.humanize_on = data.get('humanize_on', self.cfg.humanize_on)
            if hasattr(self, 'humanize_var'):
                self.humanize_var.set(self.cfg.humanize_on)
            self.cfg.break_every_s = data.get('break_every_s', self.cfg.break_every_s)
            if hasattr(self, 'break_every_var'):
                self.break_every_var.set(self.cfg.break_every_s)
            self.cfg.break_duration_s = data.get('break_duration_s', self.cfg.break_duration_s)
            if hasattr(self, 'break_dur_var'):
                self.break_dur_var.set(self.cfg.break_duration_s)
            self.cfg.max_runtime_s = data.get('max_runtime_s', self.cfg.max_runtime_s)
            if hasattr(self, 'max_runtime_var'):
                self.max_runtime_var.set(self.cfg.max_runtime_s)

            # Precision
            self.cfg.use_precise_mode = data.get('use_precise_mode', self.cfg.use_precise_mode)
            if hasattr(self, 'precise_mode_var'):
                self.precise_mode_var.set(self.cfg.use_precise_mode)

            # Derive slider strengths from current tolerances
            try:
                ts = max(0, min(100, max(
                    int(self.cfg.tile_color.tol_rgb / 0.5),
                    int(self.cfg.tile_color.tol_h / 0.2),
                    int(self.cfg.tile_color.tol_s),
                    int(self.cfg.tile_color.tol_v),
                )))
                if hasattr(self, 'detect_strength_tile_var'):
                    self.detect_strength_tile_var.set(ts)
            except Exception:
                pass
            try:
                vals = []
                for s in self.cfg.monster_colors:
                    vals.append(max(
                        int(s.tol_rgb / 0.5),
                        int(s.tol_h / 0.2),
                        int(s.tol_s),
                        int(s.tol_v),
                    ))
                ms = max(0, min(100, (max(vals) if vals else 50)))
                if hasattr(self, 'detect_strength_monster_var'):
                    self.detect_strength_monster_var.set(ms)
            except Exception:
                pass
            try:
                hs = max(0, min(100, max(
                    int(self.cfg.hpbar_color.tol_rgb / 0.5),
                    int(self.cfg.hpbar_color.tol_h / 0.2),
                    int(self.cfg.hpbar_color.tol_s),
                    int(self.cfg.hpbar_color.tol_v),
                )))
                if hasattr(self, 'detect_strength_hp_var'):
                    self.detect_strength_hp_var.set(hs)
            except Exception:
                pass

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
                'monster_scan_step': self.cfg.monster_scan_step,
                'monster_morph_open_iters': self.cfg.monster_morph_open_iters,
                'monster_morph_close_iters': self.cfg.monster_morph_close_iters,
                'monster_sat_min': self.cfg.monster_sat_min,
                'monster_val_min': self.cfg.monster_val_min,
                'monster_exclude_tile_color': self.cfg.monster_exclude_tile_color,
                'monster_exclude_tile_dilate': self.cfg.monster_exclude_tile_dilate,
                'monster_use_lab_assist': self.cfg.monster_use_lab_assist,
                'monster_lab_tolerance': self.cfg.monster_lab_tolerance,
                'detect_tiles': self.cfg.detect_tiles,
                'detect_monsters': self.cfg.detect_monsters,
                'tile_min_area': self.cfg.tile_min_area,
                'monster_min_area': self.cfg.monster_min_area,
                'search_roi': ({
                    'left': self.cfg.search_roi.left,
                    'top': self.cfg.search_roi.top,
                    'width': self.cfg.search_roi.width,
                    'height': self.cfg.search_roi.height
                } if self.cfg.search_roi else None),
                'hpbar_detect_enabled': self.cfg.hpbar_detect_enabled,
                'hpbar_color': {
                    'rgb': self.cfg.hpbar_color.rgb,
                    'tol_rgb': self.cfg.hpbar_color.tol_rgb,
                    'tol_h': self.cfg.hpbar_color.tol_h,
                    'tol_s': self.cfg.hpbar_color.tol_s,
                    'tol_v': self.cfg.hpbar_color.tol_v,
                },
                'hpbar_roi': ({
                    'left': self.cfg.hpbar_roi.left,
                    'top': self.cfg.hpbar_roi.top,
                    'width': self.cfg.hpbar_roi.width,
                    'height': self.cfg.hpbar_roi.height
                } if self.cfg.hpbar_roi else None),
                'debug_overlay': self.cfg.debug_overlay,
                'overlay_mode': self.cfg.overlay_mode,
                'enable_monster_full_fallback': self.cfg.enable_monster_full_fallback,
                'debug_save_snapshots': self.cfg.debug_save_snapshots,
                'post_combat_delay_min_s': self.cfg.post_combat_delay_min_s,
                'post_combat_delay_max_s': self.cfg.post_combat_delay_max_s,
                'humanize_on': self.cfg.humanize_on,
                'break_every_s': self.cfg.break_every_s,
                'break_duration_s': self.cfg.break_duration_s,
                'max_runtime_s': self.cfg.max_runtime_s,
                'use_precise_mode': self.cfg.use_precise_mode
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

    def set_roi(self):
        self.sync_config()
        if self.bot.set_roi_interactive():
            self.log("ROI set")

    def set_search_roi(self):
        self.sync_config()
        # Prefer screenshot-based ROI selection to avoid an overlay over the client
        roi = self._screenshot_roi_select(title="Select Search ROI")
        if roi is None:
            # Fallback to live overlay method if screenshot select failed/cancelled
            roi = self._interactive_roi_select(title="Select Search ROI")
        if roi:
            self.cfg.search_roi = ROI(*roi)
            self.log("Search ROI set")

    def set_hp_roi(self):
        self.sync_config()
        # Prefer screenshot-based ROI selection
        roi = self._screenshot_roi_select(title="Select HP ROI")
        if roi is None:
            roi = self._interactive_roi_select(title="Select HP ROI")
        if roi:
            self.cfg.hpbar_roi = ROI(*roi)
            self.log("HP ROI set")

    def _screenshot_roi_select(self, title: str = "Select ROI"):
        """Pick ROI by capturing a screenshot of the game window and drawing a rectangle on it.
        Supports re-drawing without closing; confirm with Enter or the Confirm button."""
        # Focus window and get its bbox
        try:
            self.bot.cap.focus_window(self.cfg.window_title)
        except Exception:
            pass
        base_bbox = self.bot.cap.get_window_bbox()
        if not base_bbox or base_bbox.get("width", 0) <= 0 or base_bbox.get("height", 0) <= 0:
            messagebox.showwarning("ROI", "Geen window bbox gevonden")
            return None

        # Capture screenshot of the window
        try:
            frame = self.bot.cap.capture(base_bbox)
        except Exception as e:
            self.log(f"ROI screenshot capture failed: {e}")
            return None

        # Convert BGR (cv2) to RGB for Tk display
        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        except Exception:
            rgb = frame[:, :, ::-1]

        img_h, img_w = rgb.shape[:2]

        # Build a simple picker window with the screenshot
        win = tk.Toplevel(self.root)
        win.title(title)
        win.attributes("-topmost", True)
        # Canvas for image and rectangle
        canvas = tk.Canvas(win, width=img_w, height=img_h, bg="black", highlightthickness=0)
        canvas.pack()

        pil_img = Image.fromarray(rgb)
        photo = ImageTk.PhotoImage(pil_img)
        canvas.create_image(0, 0, anchor="nw", image=photo)
        canvas.image = photo  # keep reference

        first = {"x": None, "y": None}
        rect_id = None
        text_id = None
        result = {"roi": None}
        sel = {"x0": None, "y0": None, "x1": None, "y1": None}
        flags = {"constrain_square": False}

        def draw_rect(x, y):
            nonlocal rect_id
            nonlocal text_id
            if first["x"] is None or first["y"] is None:
                return
            # Apply optional square constraint while dragging
            dx = x - first["x"]
            dy = y - first["y"]
            if flags["constrain_square"]:
                side = max(abs(dx), abs(dy)) or 0
                x = first["x"] + (side if dx >= 0 else -side)
                y = first["y"] + (side if dy >= 0 else -side)

            x0 = min(first["x"], x)
            y0 = min(first["y"], y)
            x1 = max(first["x"], x)
            y1 = max(first["y"], y)
            if rect_id is not None:
                canvas.delete(rect_id)
            rect_id = canvas.create_rectangle(x0, y0, x1, y1, outline="deepskyblue", width=2)
            # Update size label
            if text_id is not None:
                canvas.delete(text_id)
            w = max(0, int(x1 - x0))
            h = max(0, int(y1 - y0))
            label = f"{w} x {h}"
            tx = min(x0, x1) + 6
            ty = min(y0, y1) - 10 if (min(y0, y1) - 10) > 0 else (max(y0, y1) + 14)
            text_id = canvas.create_text(tx, ty, text=label, fill="white", anchor="w",
                                         font=("TkDefaultFont", 9, "bold"))

        def on_press(evt):
            first["x"], first["y"] = evt.x, evt.y

        def on_move(evt):
            draw_rect(evt.x, evt.y)

        def on_release(evt):
            # Update selection but do not close; allows re-drawing
            if first["x"] is None or first["y"] is None:
                return
            # Prefer the current rectangle on canvas if it exists (handles Shift constraint)
            if rect_id is not None:
                try:
                    x0, y0, x1, y1 = canvas.coords(rect_id)
                    sel["x0"], sel["y0"], sel["x1"], sel["y1"] = int(x0), int(y0), int(x1), int(y1)
                    return
                except Exception:
                    pass
            # Fallback to raw event coordinates
            x0 = min(first["x"], evt.x)
            y0 = min(first["y"], evt.y)
            x1 = max(first["x"], evt.x)
            y1 = max(first["y"], evt.y)
            sel["x0"], sel["y0"], sel["x1"], sel["y1"] = x0, y0, x1, y1

        def on_confirm(evt=None):
            # Confirm current selection and close if valid
            if sel["x0"] is None or sel["y0"] is None or sel["x1"] is None or sel["y1"] is None:
                return
            w = max(0, sel["x1"] - sel["x0"])
            h = max(0, sel["y1"] - sel["y0"])
            if w >= 2 and h >= 2:
                left = base_bbox["left"] + sel["x0"]
                top = base_bbox["top"] + sel["y0"]
                result["roi"] = (left, top, w, h)
            win.destroy()

        def on_right(evt):
            result["roi"] = None
            win.destroy()

        def on_escape(evt):
            result["roi"] = None
            win.destroy()

        def on_reset(evt=None):
            # Clear current selection and rectangle
            nonlocal rect_id
            nonlocal text_id
            first["x"], first["y"] = None, None
            sel["x0"], sel["y0"], sel["x1"], sel["y1"] = None, None, None, None
            if rect_id is not None:
                canvas.delete(rect_id)
                rect_id = None
            if text_id is not None:
                canvas.delete(text_id)
                text_id = None

        # Key bindings to control constraints
        def on_shift_press(evt):
            flags["constrain_square"] = True

        def on_shift_release(evt):
            flags["constrain_square"] = False

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_move)
        canvas.bind("<ButtonRelease-1>", on_release)
        canvas.bind("<Button-3>", on_right)
        win.bind("<Escape>", on_escape)
        win.bind("<Return>", on_confirm)
        win.bind("<Shift_L>", on_shift_press)
        win.bind("<Shift_R>", on_shift_press)
        win.bind("<KeyRelease-Shift_L>", on_shift_release)
        win.bind("<KeyRelease-Shift_R>", on_shift_release)

        # Keep on top and show minimal instructions/buttons
        win.focus_force()
        win.grab_set()
        try:
            import tkinter.ttk as ttk
            info = tk.Label(win, text="Drag to draw ROI (size shown). Hold Shift for square. Enter=Confirm, Esc/Right-click=Cancel. Drag again to re-draw.", anchor="w")
            info.pack(fill="x", padx=4, pady=2)
            btns = ttk.Frame(win)
            btns.pack(fill="x", padx=4, pady=2)
            ttk.Button(btns, text="Confirm (Enter)", command=on_confirm).pack(side="left")
            ttk.Button(btns, text="Reset", command=on_reset).pack(side="left", padx=6)
            ttk.Button(btns, text="Cancel (Esc)", command=lambda: on_escape(None)).pack(side="left")
        except Exception:
            pass

        win.wait_window()
        return result["roi"]

    def _interactive_roi_select(self, title: str = "Select ROI"):
        """Interactive ROI selection: click first corner, move mouse to preview rectangle, click to confirm."""
        # Try to focus window for accurate screen coords
        try:
            self.bot.cap.focus_window(self.cfg.window_title)
        except Exception:
            pass

        # Get base bbox for overlay positioning
        base_bbox = self.bot.cap.get_window_bbox()
        if not base_bbox or base_bbox.get("width", 0) <= 0 or base_bbox.get("height", 0) <= 0:
            messagebox.showwarning("ROI", "Geen window bbox gevonden")
            return None

        # Transient overlay window for guidance
        guide = tk.Toplevel(self.root)
        guide.title(title)
        guide.attributes("-topmost", True)
        guide.overrideredirect(True)
        w = base_bbox["width"]; h = base_bbox["height"]; l = base_bbox["left"]; t = base_bbox["top"]
        guide.geometry(f"{w}x{h}+{l}+{t}")
        cv = tk.Canvas(guide, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        try:
            guide.wm_attributes("-alpha", 0.3)
        except Exception:
            pass
        # Use a valid color name; empty string can raise on some Tk versions
        cv.configure(bg="black")

        first = {"x": None, "y": None}
        rect_id = None

        def draw_preview(x, y):
            nonlocal rect_id
            if first["x"] is None or first["y"] is None:
                return
            x0 = min(first["x"], x)
            y0 = min(first["y"], y)
            x1 = max(first["x"], x)
            y1 = max(first["y"], y)
            if rect_id is not None:
                cv.delete(rect_id)
            rect_id = cv.create_rectangle(x0, y0, x1, y1, outline="deepskyblue", width=3)

        def on_move(evt):
            draw_preview(evt.x, evt.y)

        result = {"roi": None}

        def on_click(evt):
            if first["x"] is None:
                first["x"], first["y"] = evt.x, evt.y
            else:
                x0 = min(first["x"], evt.x)
                y0 = min(first["y"], evt.y)
                x1 = max(first["x"], evt.x)
                y1 = max(first["y"], evt.y)
                left = l + x0
                top = t + y0
                width = max(0, x1 - x0)
                height = max(0, y1 - y0)
                if width >= 2 and height >= 2:
                    result["roi"] = (left, top, width, height)
                guide.destroy()

        def on_right(evt):
            result["roi"] = None
            guide.destroy()

        cv.bind("<Motion>", on_move)
        cv.bind("<Button-1>", on_click)
        cv.bind("<Button-3>", on_right)
        guide.focus_force()
        guide.grab_set()
        guide.wait_window()
        return result["roi"]

    def list_profiles(self):
        try:
            files = [f for f in os.listdir(self.profiles_dir) if f.endswith('.json')]
            return files
        except:
            return []

    def sync_config(self):
        # Sync GUI values to config
        self.cfg.window_title = self.title_var.get()
        
        # Map per-category strength sliders to tolerances
        # Helper to convert 0-100 slider to tolerances
        def to_tols(v: int):
            rgb = max(0, min(50, int(v * 0.5)))
            h = max(0, min(20, int(v * 0.2)))
            sv = max(0, min(100, int(v)))
            return rgb, h, sv

        # Tile
        t_strength = int(getattr(self, 'detect_strength_tile_var', tk.IntVar(value=50)).get())
        t_rgb, t_h, t_sv = to_tols(t_strength)
        self.cfg.tile_color.tol_rgb = t_rgb
        self.cfg.tile_color.tol_h = t_h
        self.cfg.tile_color.tol_s = t_sv
        self.cfg.tile_color.tol_v = t_sv

        # Monster (apply to all monster_colors)
        m_strength = int(getattr(self, 'detect_strength_monster_var', tk.IntVar(value=50)).get())
        m_rgb, m_h, m_sv = to_tols(m_strength)
        for color in self.cfg.monster_colors:
            color.tol_rgb = m_rgb
            color.tol_h = m_h
            color.tol_s = m_sv
            color.tol_v = m_sv

        # HP bar
        h_strength = int(getattr(self, 'detect_strength_hp_var', tk.IntVar(value=50)).get())
        h_rgb, h_h, h_sv = to_tols(h_strength)
        self.cfg.hpbar_color.tol_rgb = h_rgb
        self.cfg.hpbar_color.tol_h = h_h
        self.cfg.hpbar_color.tol_s = h_sv
        self.cfg.hpbar_color.tol_v = h_sv
        
        # Other settings
        self.cfg.search_step = self.step_var.get()
        self.cfg.around_tile_radius = self.radius_var.get()
        self.cfg.scan_interval = self.interval_var.get()
        self.cfg.monster_scan_step = self.mon_scan_step_var.get()
        # Backwards-compat: if these vars no longer exist in UI, keep current cfg
        self.cfg.detect_tiles = getattr(self, 'detect_tiles_var', tk.BooleanVar(value=self.cfg.detect_tiles)).get()
        self.cfg.detect_monsters = getattr(self, 'detect_monsters_var', tk.BooleanVar(value=self.cfg.detect_monsters)).get()
        self.cfg.tile_min_area = getattr(self, 'tile_area_var', tk.IntVar(value=self.cfg.tile_min_area)).get()
        self.cfg.monster_min_area = getattr(self, 'mon_area_var', tk.IntVar(value=self.cfg.monster_min_area)).get()
        # Single ROI approach: rely on search_roi when set
        self.cfg.hpbar_detect_enabled = self.hp_detect_var.get()
        self.cfg.debug_overlay = self.debug_var.get()
        self.cfg.overlay_mode = getattr(self, 'overlay_mode_var', tk.StringVar(value=self.cfg.overlay_mode)).get()
        self.cfg.enable_monster_full_fallback = getattr(self, 'mon_full_fallback_var', tk.BooleanVar(value=self.cfg.enable_monster_full_fallback)).get()
        self.cfg.debug_save_snapshots = getattr(self, 'save_snaps_var', tk.BooleanVar(value=self.cfg.debug_save_snapshots)).get()
        # Click: single post-combat wait
        wait = float(getattr(self, 'post_combat_wait_var', tk.DoubleVar(value=self.cfg.post_combat_delay_max_s)).get())
        self.cfg.post_combat_delay_min_s = wait
        self.cfg.post_combat_delay_max_s = wait
        # Humanization & limits
        self.cfg.humanize_on = getattr(self, 'humanize_var', tk.BooleanVar(value=self.cfg.humanize_on)).get()
        self.cfg.break_every_s = getattr(self, 'break_every_var', tk.DoubleVar(value=self.cfg.break_every_s)).get()
        self.cfg.break_duration_s = getattr(self, 'break_dur_var', tk.DoubleVar(value=self.cfg.break_duration_s)).get()
        self.cfg.max_runtime_s = getattr(self, 'max_runtime_var', tk.DoubleVar(value=self.cfg.max_runtime_s)).get()
        # Precision
        self.cfg.use_precise_mode = getattr(self, 'precise_mode_var', tk.BooleanVar(value=self.cfg.use_precise_mode)).get()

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
        except Exception:
            self.status_var.set("Status Unknown")

    def schedule_status_refresh(self):
        self.update_status()
        self._status_after_id = self.root.after(500, self.schedule_status_refresh)

    def on_test_monster_dump(self):
        try:
            self.sync_config()
            self.bot.test_monster_detection_dump()
        except Exception as e:
            self.log(f"Test dump error: {e}")

    def on_detect_test_once(self):
        """Find one tile in ROI and then try find a monster near it; log the outcome."""
        try:
            self.sync_config()
            base_bbox = self.bot.cap.get_window_bbox()
            detect_bbox = self.bot._get_detect_bbox(base_bbox)
            frame_bgr = self.bot.cap.capture(detect_bbox)
            from ..core.detector import find_tile_centers, find_monster_near
            tiles, _ = find_tile_centers(frame_bgr, detect_bbox, self.cfg)
            if not tiles:
                self.log("[Test] Geen tile gevonden in ROI")
                return
            # pick center-most tile
            wcx = detect_bbox["left"] + detect_bbox["width"] // 2
            wcy = detect_bbox["top"] + detect_bbox["height"] // 2
            tiles.sort(key=lambda p: (p[0]-wcx)**2 + (p[1]-wcy)**2)
            t = tiles[0]
            self.log(f"[Test] Tile gevonden op {t}")
            mpt, mcontours, rb = find_monster_near(self.bot.cap.capture, detect_bbox, t, self.cfg)
            if mpt:
                self.log(f"[Test] Monster gevonden op {mpt}")
            else:
                self.log("[Test] Geen monster gevonden rond tile")
        except Exception as e:
            self.log(f"[Test] Detect test error: {e}")

    def on_run_quick_debug(self):
        """Launch the tools/quick_debug.py harness with current settings."""
        try:
            # Sync current GUI settings into cfg
            self.sync_config()

            # Resolve project root and script path
            proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
            script_path = os.path.join(proj_root, "tools", "quick_debug.py")
            if not os.path.isfile(script_path):
                messagebox.showerror("Quick Debug", f"Script not found: {script_path}")
                return

            # Strength sliders
            t_strength = int(getattr(self, 'detect_strength_tile_var', tk.IntVar(value=50)).get())
            m_strength = int(getattr(self, 'detect_strength_monster_var', tk.IntVar(value=50)).get())
            h_strength = int(getattr(self, 'detect_strength_hp_var', tk.IntVar(value=50)).get())

            args = [
                sys.executable,
                script_path,
                "--frames", "30",
                "--sleep", "0.15",
                "--window-title", str(self.title_var.get() or self.cfg.window_title),
                "--step", str(int(self.step_var.get())),
                "--monster-step", str(int(self.mon_scan_step_var.get())),
                "--radius", str(int(self.radius_var.get())),
                "--tile-strength", str(t_strength),
                "--monster-strength", str(m_strength),
                "--hp-strength", str(h_strength),
                "--debug-snapshots",
            ]

            if bool(self.qd_set_rois_var.get()):
                args.append("--set-rois")

            # Colors
            tr, tg, tb = self.cfg.tile_color.rgb
            args += ["--tile-rgb", f"{tr},{tg},{tb}"]

            if self.cfg.hpbar_detect_enabled:
                hr, hg, hb = self.cfg.hpbar_color.rgb
                args += ["--hp-rgb", f"{hr},{hg},{hb}"]
            else:
                args.append("--skip-hp")

            for spec in list(self.cfg.monster_colors or []):
                try:
                    r, g, b = spec.rgb
                    args += ["--monster-rgb", f"{r},{g},{b}"]
                except Exception:
                    continue

            # Min area
            try:
                args += ["--monster-min-area", str(int(self.cfg.monster_min_area))]
                args += ["--tile-min-area", str(int(self.cfg.tile_min_area))]
            except Exception:
                pass

            subprocess.Popen(args, cwd=proj_root)
            self.log("[QuickDebug] Launched quick_debug with current settings (see outputs/)")
        except Exception as e:
            messagebox.showerror("Quick Debug", f"Failed to launch: {e}")

    def open_advanced_monster(self):
        """Open a compact window with advanced monster detection tuning options."""
        win = tk.Toplevel(self.root)
        win.title("Advanced Monster Detection")
        win.attributes("-topmost", True)
        frm = ttk.Frame(win)
        frm.pack(fill="both", expand=True, padx=8, pady=8)

        # Gating
        ttk.Label(frm, text="Saturation min (0-255)").grid(row=0, column=0, sticky="w")
        sat_var = tk.IntVar(value=int(getattr(self.cfg, "monster_sat_min", 0)))
        ttk.Spinbox(frm, from_=0, to=255, textvariable=sat_var, width=7).grid(row=0, column=1, padx=5)

        ttk.Label(frm, text="Value min (0-255)").grid(row=1, column=0, sticky="w")
        val_var = tk.IntVar(value=int(getattr(self.cfg, "monster_val_min", 0)))
        ttk.Spinbox(frm, from_=0, to=255, textvariable=val_var, width=7).grid(row=1, column=1, padx=5)

        # Tile exclusion
        excl_var = tk.BooleanVar(value=bool(getattr(self.cfg, "monster_exclude_tile_color", True)))
        ttk.Checkbutton(frm, text="Exclude tile color", variable=excl_var).grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Label(frm, text="Tile dilate iters").grid(row=3, column=0, sticky="w")
        dil_var = tk.IntVar(value=int(getattr(self.cfg, "monster_exclude_tile_dilate", 1)))
        ttk.Spinbox(frm, from_=0, to=5, textvariable=dil_var, width=7).grid(row=3, column=1, padx=5)

        # Morphology
        ttk.Label(frm, text="Open iters").grid(row=4, column=0, sticky="w")
        open_var = tk.IntVar(value=int(getattr(self.cfg, "monster_morph_open_iters", 1)))
        ttk.Spinbox(frm, from_=0, to=5, textvariable=open_var, width=7).grid(row=4, column=1, padx=5)
        ttk.Label(frm, text="Close iters").grid(row=5, column=0, sticky="w")
        close_var = tk.IntVar(value=int(getattr(self.cfg, "monster_morph_close_iters", 1)))
        ttk.Spinbox(frm, from_=0, to=5, textvariable=close_var, width=7).grid(row=5, column=1, padx=5)

        # Lab assist
        lab_var = tk.BooleanVar(value=bool(getattr(self.cfg, "monster_use_lab_assist", False)))
        ttk.Checkbutton(frm, text="Enable Lab assist", variable=lab_var).grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Label(frm, text="Lab tolerance (dE)").grid(row=7, column=0, sticky="w")
        lab_thr_var = tk.IntVar(value=int(getattr(self.cfg, "monster_lab_tolerance", 18)))
        ttk.Spinbox(frm, from_=5, to=60, textvariable=lab_thr_var, width=7).grid(row=7, column=1, padx=5)

        # Buttons
        btns = ttk.Frame(frm)
        btns.grid(row=8, column=0, columnspan=2, pady=8, sticky="e")
        def apply_and_close():
            try:
                self.cfg.monster_sat_min = int(sat_var.get())
                self.cfg.monster_val_min = int(val_var.get())
                self.cfg.monster_exclude_tile_color = bool(excl_var.get())
                self.cfg.monster_exclude_tile_dilate = int(dil_var.get())
                self.cfg.monster_morph_open_iters = int(open_var.get())
                self.cfg.monster_morph_close_iters = int(close_var.get())
                self.cfg.monster_use_lab_assist = bool(lab_var.get())
                self.cfg.monster_lab_tolerance = int(lab_thr_var.get())
                self.log("Advanced monster settings applied")
            except Exception as e:
                self.log(f"Advanced settings error: {e}")
            win.destroy()
        ttk.Button(btns, text="Apply", command=apply_and_close).pack(side="right", padx=4)
        ttk.Button(btns, text="Close", command=win.destroy).pack(side="right")