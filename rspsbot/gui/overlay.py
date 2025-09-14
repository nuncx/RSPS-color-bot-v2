import tkinter as tk

class OverlayWindow(tk.Toplevel):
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
            # Prefer last detection bbox; fallback to current window bbox so overlay works when bot is idle
            bbox = self.bot.last_frame_bbox
            if not bbox:
                try:
                    bbox = self.bot.cap.get_window_bbox()
                except Exception:
                    bbox = None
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
            # Use last detection bbox if available; otherwise current window bbox
            bbox = self.bot.last_frame_bbox
            if not bbox:
                try:
                    bbox = self.bot.cap.get_window_bbox()
                except Exception:
                    bbox = None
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

            # General ROI removed to enforce single Search ROI

            # Search ROI (blue) - always show when set
            search_roi = getattr(self.cfg, "search_roi", None)
            if search_roi is not None:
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