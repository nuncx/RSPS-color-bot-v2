import threading
import time
import sys
from typing import Tuple, Dict, Optional
import math
import pyautogui

from .config import BotConfig, ROI
from .capture import Capture
from .detector import find_tile_centers, find_monster_near

# Hotkeys: keyboard (indien mogelijk) of fallback pynput
KEYBOARD_AVAILABLE = False
try:
    import keyboard  # pip install keyboard
    KEYBOARD_AVAILABLE = True
except Exception:
    pass

PYNPUT_AVAILABLE = False
if not KEYBOARD_AVAILABLE:
    try:
        from pynput import keyboard as pynput_keyboard  # pip install pynput
        PYNPUT_AVAILABLE = True
    except Exception:
        pass

pyautogui.FAILSAFE = True


class VeladorBot:
    def __init__(self, cfg: BotConfig):
        self.cfg = cfg
        self.cap = Capture()
        self._stop = threading.Event()
        self._running = threading.Event()
        self._paused = threading.Event()
        self._paused.clear()

        # detectiestatus
        self.last_tile_contours = None
        self.last_monster_contours = None
        self.last_extra_contours = None
        self.last_hpbar_contours = None
        self.last_hpbar_match_count = 0
        self.last_frame_bbox = None
        self.in_combat = False

        # timers
        self._idle_counter = 0
        self._run_start_ts: Optional[float] = None
        self._last_break_ts: Optional[float] = None

        # anti-overclick
        self._last_click_time: float = 0.0
        self._last_click_pos: Optional[Tuple[int, int]] = None

        # Hotkeys registreren
        self._hk_listener = None
        if KEYBOARD_AVAILABLE:
            try:
                keyboard.add_hotkey("F7", self.stop)
                keyboard.add_hotkey("F8", self.toggle_pause)
                print("[Hotkeys] keyboard: F7=Stop, F8=Pause/Resume")
            except Exception as e:
                print("[Hotkeys] keyboard init faalde:", e, file=sys.stderr)
        elif PYNPUT_AVAILABLE:
            def on_press(key):
                try:
                    if key == pynput_keyboard.Key.f7:
                        self.stop()
                    elif key == pynput_keyboard.Key.f8:
                        self.toggle_pause()
                except Exception:
                    pass
            self._hk_listener = pynput_keyboard.Listener(on_press=on_press)
            self._hk_listener.daemon = True
            self._hk_listener.start()
            print("[Hotkeys] pynput: F7=Stop, F8=Pause/Resume")
        else:
            print("[Hotkeys] Geen keyboard/pynput beschikbaar; F7/F8 uitgeschakeld", file=sys.stderr)

    # ------------- Controls -------------
    def toggle_pause(self):
        if self._paused.is_set():
            self._paused.clear()
        else:
            self._paused.set()

    def start(self):
        if self._running.is_set():
            return
        self._stop.clear()
        self._paused.clear()
        self._run_start_ts = time.time()
        self._last_break_ts = time.time()
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self._stop.set()
        if hasattr(self, "_hk_listener") and self._hk_listener:
            try:
                self._hk_listener.stop()
            except Exception:
                pass

    # ------------- Helpers -------------
    def _get_detect_bbox(self, base_bbox: dict) -> dict:
        if self.cfg.use_search_roi_only and self.cfg.search_roi is not None:
            wl, wt, ww, wh = base_bbox["left"], base_bbox["top"], base_bbox["width"], base_bbox["height"]
            r = self.cfg.search_roi
            l = max(wl, r.left)
            t = max(wt, r.top)
            rgt = min(wl + ww, r.left + r.width)
            btm = min(wt + wh, r.top + r.height)
            if rgt > l and btm > t:
                return {"left": l, "top": t, "width": rgt - l, "height": btm - t}
        return base_bbox

    def _rand_between(self, a: float, b: float) -> float:
        import random
        return a + (b - a) * random.random()

    def _human_pause(self, base: float, jitter: float = 0.15):
        if not self.cfg.humanize_on:
            time.sleep(base)
            return
        import random
        time.sleep(max(0.0, base + random.uniform(-jitter, jitter)))

    def _click_point_from_contour(self, contour, roi_bbox: dict) -> Tuple[int, int]:
        import cv2
        x, y, w, h = cv2.boundingRect(contour)
        if w <= 0 or h <= 0:
            return roi_bbox["left"] + roi_bbox["width"] // 2, roi_bbox["top"] + roi_bbox["height"] // 2
        cx = x + w / 2.0
        cy = y + h / 2.0
        jx = min(2.0, max(0.0, w * 0.1)) * self._rand_between(-0.5, 0.5)
        jy = min(2.0, max(0.0, h * 0.1)) * self._rand_between(-0.5, 0.5)
        cx_j = max(x + 1, min(x + w - 1, cx + jx))
        cy_j = max(y + 1, min(y + h - 1, cy + jy))
        step = max(1, self.cfg.search_step // 2)
        abs_x = int(roi_bbox["left"] + cx_j * step)
        abs_y = int(roi_bbox["top"] + cy_j * step)
        return abs_x, abs_y

    def _human_move_click(self, pos: Tuple[int, int], detect_bbox: dict) -> bool:
        x, y = pos
        if not (detect_bbox["left"] <= x <= detect_bbox["left"] + detect_bbox["width"] and
                detect_bbox["top"] <= y <= detect_bbox["top"] + detect_bbox["height"]):
            return False
        now = time.time()
        if now - self._last_click_time < self.cfg.min_monster_click_cooldown_s:
            return False
        if self._last_click_pos is not None:
            dx = x - self._last_click_pos[0]
            dy = y - self._last_click_pos[1]
            if math.hypot(dx, dy) < self.cfg.min_monster_click_distance_px:
                return False

        dur = self._rand_between(0.04, 0.10) if self.cfg.humanize_on else 0.05
        pyautogui.moveTo(x, y, duration=dur)
        pyautogui.mouseDown()
        self._human_pause(self.cfg.click_delay, jitter=0.02)
        pyautogui.mouseUp()

        self._last_click_time = now
        self._last_click_pos = (x, y)
        return True

    def _hpbar_present(self) -> bool:
        if not self.cfg.hpbar_detect_enabled or self.cfg.hpbar_roi is None:
            self.last_hpbar_contours = None
            self.last_hpbar_match_count = 0
            return False
        roi: ROI = self.cfg.hpbar_roi
        hp_roi = {"left": roi.left, "top": roi.top, "width": roi.width, "height": roi.height}
        try:
            from .detector import find_hpbar_in_roi
            present, contours, match_count = find_hpbar_in_roi(self.cap.capture, hp_roi, self.cfg)
            self.last_hpbar_contours = contours
            self.last_hpbar_match_count = match_count
            return present
        except Exception:
            self.last_hpbar_contours = None
            self.last_hpbar_match_count = 0
            return False

    def _maybe_take_break(self):
        if not self.cfg.humanize_on:
            return
        if self.cfg.break_every_s <= 0 or self.cfg.break_duration_s <= 0:
            return
        now = time.time()
        if self._last_break_ts is None:
            self._last_break_ts = now
            return
        if now - self._last_break_ts >= self.cfg.break_every_s:
            time.sleep(self.cfg.break_duration_s)
            self._last_break_ts = time.time()

    def _runtime_exceeded(self) -> bool:
        if self.cfg.max_runtime_s <= 0:
            return False
        if self._run_start_ts is None:
            return False
        return (time.time() - self._run_start_ts) >= self.cfg.max_runtime_s

    # ------------- Main loop -------------
    def run(self):
        self._running.set()
        try:
            if not self.cap.focus_window(self.cfg.window_title):
                print("Kon het game-venster niet activeren. Fallback: primair scherm.", file=sys.stderr)

            while not self._stop.is_set():
                while self._paused.is_set() and not self._stop.is_set():
                    time.sleep(0.1)

                if self._runtime_exceeded():
                    break

                base_bbox = self.cap.get_window_bbox()
                detect_bbox = self._get_detect_bbox(base_bbox)

                frame_bgr = self.cap.capture(detect_bbox)

                self.in_combat = self._hpbar_present()

                tile_centers, tile_cnts = find_tile_centers(frame_bgr, detect_bbox, self.cfg)
                self.last_tile_contours = tile_cnts
                self.last_frame_bbox = detect_bbox

                # Extra overlay (optioneel)
                try:
                    from .detector import find_extra_monster_centers
                    _, extra_cnts = find_extra_monster_centers(frame_bgr, detect_bbox, self.cfg)
                    self.last_extra_contours = extra_cnts
                except Exception:
                    self.last_extra_contours = None

                if self.in_combat:
                    self._human_pause(self.cfg.scan_interval, jitter=self.cfg.scan_interval * 0.2)
                    continue

                # Sorteer tiles op nabijheid van detect_bbox centrum
                wcx = detect_bbox["left"] + detect_bbox["width"] // 2
                wcy = detect_bbox["top"] + detect_bbox["height"] // 2
                tile_centers.sort(key=lambda p: (p[0] - wcx) ** 2 + (p[1] - wcy) ** 2)

                found_click = False
                for tc in tile_centers:
                    if self._stop.is_set():
                        break
                    pos, mon_cnts, roi_bbox = find_monster_near(self.cap.capture, detect_bbox, tc, self.cfg, mode="closest")
                    self.last_monster_contours = mon_cnts
                    if mon_cnts:
                        import cv2
                        # kies contour "closest" in detector; hier alleen klik
                        chosen = max(mon_cnts, key=lambda c: cv2.contourArea(c))
                        if cv2.contourArea(chosen) < 10:
                            continue
                        safe_point = self._click_point_from_contour(chosen, roi_bbox)
                        if self._human_move_click(safe_point, detect_bbox):
                            self._human_pause(self.cfg.click_after_found_sleep, jitter=0.1)
                            found_click = True
                            break

                if not found_click and not tile_centers:
                    self._idle_counter += 1
                    if self._idle_counter > 20 and self.cfg.humanize_on:
                        self._human_pause(self._rand_between(0.4, 0.8))
                        self._idle_counter = 0
                else:
                    self._idle_counter = 0

                self._maybe_take_break()
                self._human_pause(self.cfg.scan_interval, jitter=self.cfg.scan_interval * 0.2)

        finally:
            self._running.clear()