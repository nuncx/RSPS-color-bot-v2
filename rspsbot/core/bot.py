import threading
import time
import sys
import random
import math
from typing import Tuple, Dict, Optional
import pyautogui

from .config import BotConfig, ROI
from .capture import Capture
from .detector import find_tile_centers, find_monster_near, find_extra_monster_centers, find_hpbar_in_roi
from .detector import dump_monster_debug

# Hotkeys: keyboard (if possible) or fallback pynput
KEYBOARD_AVAILABLE = False
try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except ImportError:
    pass

PYNPUT_AVAILABLE = False
if not KEYBOARD_AVAILABLE:
    try:
        from pynput import keyboard as pynput_keyboard
        PYNPUT_AVAILABLE = True
    except ImportError:
        pass

pyautogui.FAILSAFE = True


class RSPSBot:
    def __init__(self, cfg: BotConfig):
        self.cfg = cfg
        self.cap = Capture()
        self._stop = threading.Event()
        self._running = threading.Event()
        self._paused = threading.Event()
        self._paused.clear()

        # detection status
        self.last_tile_contours = None
        self.last_monster_contours = None
        self.last_extra_contours = None
        self.last_hpbar_contours = None
        self.last_hpbar_match_count = 0
        self.last_frame_bbox = None
        self.in_combat = False
        self._last_combat_seen_ts = None
        self._last_debug_log_ts = 0.0
        self._last_debug_dump_ts = 0.0
        self._post_combat_delay_until = None
        self._no_combat_since_ts = None
        self._attempted_attack_this_phase = False
        # Optional GUI log callback
        self.log_callback = None  # type: Optional[callable]

        # timers
        self._idle_counter = 0
        self._run_start_ts = None
        self._last_break_ts = None

        # anti-overclick
        self._last_click_time = 0.0
        self._last_click_pos = None

        # Register hotkeys
        self._hk_listener = None
        if KEYBOARD_AVAILABLE:
            try:
                keyboard.add_hotkey("F7", self.stop)
                keyboard.add_hotkey("F8", self.toggle_pause)
                # Alt+C: start ROI placement (click two corners per ROI)
                keyboard.add_hotkey("alt+c", self.hotkey_set_rois)
                # Alt+D: dump monster detection debug
                keyboard.add_hotkey("alt+d", self.test_monster_detection_dump)
                self._log("[Hotkeys] keyboard: F7=Stop, F8=Pause/Resume, Alt+C=Set ROIs")
            except Exception as e:
                self._log(f"[Hotkeys] keyboard init failed: {e}")
        elif PYNPUT_AVAILABLE:
            self._alt_pressed = False

            def on_press(key):
                try:
                    # Track Alt state
                    if key in (pynput_keyboard.Key.alt, pynput_keyboard.Key.alt_l, pynput_keyboard.Key.alt_r):
                        self._alt_pressed = True
                    # Function keys
                    if key == pynput_keyboard.Key.f7:
                        self.stop()
                    elif key == pynput_keyboard.Key.f8:
                        self.toggle_pause()
                    else:
                        # Alt + C => set ROIs
                        ch = getattr(key, "char", None)
                        if self._alt_pressed and ch is not None and ch.lower() == "c":
                            self.hotkey_set_rois()
                        if self._alt_pressed and ch is not None and ch.lower() == "d":
                            self.test_monster_detection_dump()
                except Exception:
                    pass
            def on_release(key):
                try:
                    if key in (pynput_keyboard.Key.alt, pynput_keyboard.Key.alt_l, pynput_keyboard.Key.alt_r):
                        self._alt_pressed = False
                except Exception:
                    pass
            self._hk_listener = pynput_keyboard.Listener(on_press=on_press, on_release=on_release)
            self._hk_listener.daemon = True
            self._hk_listener.start()
            self._log("[Hotkeys] pynput: F7=Stop, F8=Pause/Resume, Alt+C=Set ROIs, Alt+D=Dump debug")
        else:
            self._log("[Hotkeys] No keyboard/pynput available; F7/F8 disabled")

    # ------------- Controls -------------
    def toggle_pause(self):
        if self._paused.is_set():
            self._paused.clear()
            self._log("Bot resumed")
        else:
            self._paused.set()
            self._log("Bot paused")

    def start(self):
        if self._running.is_set():
            return
        self._stop.clear()
        self._paused.clear()
        self._run_start_ts = time.time()
        self._last_break_ts = time.time()
        # Initialize combat timer to now to avoid immediate camera adjustments on start
        self._last_combat_seen_ts = time.time()
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self._stop.set()
        if hasattr(self, "_hk_listener") and self._hk_listener:
            try:
                self._hk_listener.stop()
            except Exception:
                pass
        self._log("Bot stopped")

    # ------------- Helpers -------------
    def _get_detect_bbox(self, base_bbox: dict) -> dict:
        # Single detection ROI: if search_roi is set, always restrict detection to it
        if self.cfg.search_roi is not None:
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
        return a + (b - a) * random.random()

    def _human_pause(self, base: float, jitter: float = 0.15):
        if not self.cfg.humanize_on:
            time.sleep(base)
            return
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

    def _press_key(self, key: str, hold_s: float = 0.1):
        try:
            pyautogui.keyDown(key)
            time.sleep(max(0.0, hold_s))
            pyautogui.keyUp(key)
        except Exception:
            pass

    def _micro_adjust_camera(self):
        try:
            for k in self.cfg.micro_adjust_keys:
                self._press_key(k, hold_s=self.cfg.micro_adjust_hold_s)
                time.sleep(self.cfg.micro_adjust_gap_s)
            self._log("[Camera] Micro adjust to vary angle")
        except Exception:
            pass

    def _hpbar_present(self) -> bool:
        if not self.cfg.hpbar_detect_enabled or self.cfg.hpbar_roi is None:
            self.last_hpbar_contours = None
            self.last_hpbar_match_count = 0
            return False
        roi: ROI = self.cfg.hpbar_roi
        hp_roi = {"left": roi.left, "top": roi.top, "width": roi.width, "height": roi.height}
        try:
            present, contours, match_count = find_hpbar_in_roi(self.cap.capture, hp_roi, self.cfg)
            self.last_hpbar_contours = contours
            self.last_hpbar_match_count = match_count
            if present:
                self._last_combat_seen_ts = time.time()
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

    # ------------- Hotkey actions -------------
    def test_monster_detection_dump(self):
        """Dump current monster detection debug around the nearest tile center."""
        try:
            base_bbox = self.cap.get_window_bbox()
            detect_bbox = self._get_detect_bbox(base_bbox)
            frame_bgr = self.cap.capture(detect_bbox)
            tile_centers, _ = find_tile_centers(frame_bgr, detect_bbox, self.cfg)
            if not tile_centers:
                self._log("[Debug] No tiles to anchor monster debug dump")
                return
            # pick the center-most tile
            wcx = detect_bbox["left"] + detect_bbox["width"] // 2
            wcy = detect_bbox["top"] + detect_bbox["height"] // 2
            tile_centers.sort(key=lambda p: (p[0] - wcx) ** 2 + (p[1] - wcy) ** 2)
            tc = tile_centers[0]
            base = dump_monster_debug(self.cap.capture, detect_bbox, tc, self.cfg)
            if base:
                self._log(f"[Debug] Monster dump saved: {base}_*.png")
            else:
                self._log("[Debug] Dump failed (no ROI or error)")
        except Exception as e:
            self._log(f"[Debug] Dump error: {e}")
    def hotkey_click_rois(self):
        """Click the center point of configured ROIs (search_roi, hpbar_roi). Bypasses anti-overclick."""
        try:
            rois = []
            if self.cfg.search_roi is not None:
                rois.append(self.cfg.search_roi)
            if self.cfg.hpbar_roi is not None:
                rois.append(self.cfg.hpbar_roi)

            if not rois:
                print("[Hotkeys] Alt+C: No ROIs are set")
                return

            # Optionally ensure game window is focused
            try:
                self.cap.focus_window(self.cfg.window_title)
            except Exception:
                pass

            clicks = 0
            for r in rois:
                try:
                    cx = int(r.left + r.width / 2)
                    cy = int(r.top + r.height / 2)
                    dur = self._rand_between(0.03, 0.08) if self.cfg.humanize_on else 0.02
                    pyautogui.moveTo(cx, cy, duration=dur)
                    pyautogui.mouseDown()
                    time.sleep(max(0.0, self.cfg.click_delay))
                    pyautogui.mouseUp()
                    clicks += 1
                    # small gap between clicks to avoid merges
                    time.sleep(0.05)
                except Exception:
                    continue
            print(f"[Hotkeys] Alt+C: Clicked {clicks} ROI center(s)")
        except Exception as e:
            print("[Hotkeys] Alt+C error:", e, file=sys.stderr)

    def _capture_two_clicks(self, timeout_s: float = 25.0):
        """Capture the next two left-button mouse clicks globally. Returns list of (x,y)."""
        try:
            from pynput import mouse as pynput_mouse
        except Exception:
            print("[Hotkeys] ROI set: pynput mouse not available", file=sys.stderr)
            return None

        clicks = []
        done_event = threading.Event()

        def on_click(x, y, button, pressed):
            try:
                if not pressed:
                    return
                if str(button) == "Button.left":
                    clicks.append((int(x), int(y)))
                    if len(clicks) >= 2:
                        done_event.set()
                        return False
                elif str(button) == "Button.right":
                    # allow cancel/skip via right-click
                    clicks.clear()
                    done_event.set()
                    return False
            except Exception:
                done_event.set()
                return False

        listener = pynput_mouse.Listener(on_click=on_click)
        listener.daemon = True
        listener.start()
        done_event.wait(timeout=timeout_s)
        try:
            listener.stop()
        except Exception:
            pass
        return clicks if len(clicks) == 2 else None

    def _set_roi_from_clicks(self, label: str, assign: str) -> bool:
        print(f"[ROI] {label}: click two corners (left-click). Right-click to skip.")
        pts = self._capture_two_clicks(timeout_s=30.0)
        if not pts:
            print(f"[ROI] {label}: skipped or timed out")
            return False
        (x1, y1), (x2, y2) = pts
        left, top = min(x1, x2), min(y1, y2)
        width, height = abs(x2 - x1), abs(y2 - y1)
        if width < 2 or height < 2:
            print(f"[ROI] {label}: too small, ignored")
            return False
        roi = ROI(left, top, width, height)
        setattr(self.cfg, assign, roi)
        print(f"[ROI] {label}: set to L{left} T{top} W{width} H{height}")
        return True

    def hotkey_set_rois(self):
        """Start interactive ROI placement: Search ROI and HP ROI (single ROI model)."""
        try:
            try:
                self.cap.focus_window(self.cfg.window_title)
            except Exception:
                pass
            # Search ROI
            self._set_roi_from_clicks("Search ROI", "search_roi")
            # HP ROI
            self._set_roi_from_clicks("HP ROI", "hpbar_roi")
        except Exception as e:
            print("[Hotkeys] Set ROIs error:", e, file=sys.stderr)

    # Public helpers for GUI buttons
    def set_roi_interactive(self):
        # Legacy retained for compatibility; route to search ROI
        try:
            try:
                self.cap.focus_window(self.cfg.window_title)
            except Exception:
                pass
            return self._set_roi_from_clicks("Search ROI", "search_roi")
        except Exception as e:
            print("[ROI] set_roi_interactive error:", e, file=sys.stderr)
            return False

    def set_search_roi_interactive(self):
        try:
            try:
                self.cap.focus_window(self.cfg.window_title)
            except Exception:
                pass
            return self._set_roi_from_clicks("Search ROI", "search_roi")
        except Exception as e:
            print("[ROI] set_search_roi_interactive error:", e, file=sys.stderr)
            return False

    def set_hp_roi_interactive(self):
        try:
            try:
                self.cap.focus_window(self.cfg.window_title)
            except Exception:
                pass
            return self._set_roi_from_clicks("HP ROI", "hpbar_roi")
        except Exception as e:
            print("[ROI] set_hp_roi_interactive error:", e, file=sys.stderr)
            return False

    # ------------- Main loop -------------
    def run(self):
        self._running.set()
        try:
            if not self.cap.focus_window(self.cfg.window_title):
                self._log("Could not activate game window. Fallback: primary screen.")

            while not self._stop.is_set():
                while self._paused.is_set() and not self._stop.is_set():
                    time.sleep(0.1)

                if self._runtime_exceeded():
                    break

                base_bbox = self.cap.get_window_bbox()
                detect_bbox = self._get_detect_bbox(base_bbox)

                frame_bgr = self.cap.capture(detect_bbox)

                # Detect tiles first so overlay info updates regardless of combat state
                tile_centers, tile_cnts = ([], None)
                if self.cfg.detect_tiles:
                    tile_centers, tile_cnts = find_tile_centers(frame_bgr, detect_bbox, self.cfg)
                self.last_tile_contours = tile_cnts if self.cfg.debug_overlay else None
                self.last_frame_bbox = detect_bbox

                # Extra overlay (optional)
                try:
                    if self.cfg.detect_monsters:
                        _, extra_cnts = find_extra_monster_centers(frame_bgr, detect_bbox, self.cfg)
                        self.last_extra_contours = extra_cnts if self.cfg.debug_overlay else None
                except Exception:
                    self.last_extra_contours = None

                # Populate monster contours for overlay preview regardless of click gating
                # This helps debugging cases where tiles are found but monsters appear "missing" in the overlay
                try:
                    if self.cfg.debug_overlay and self.cfg.detect_monsters and tile_centers:
                        # Use the center-most tile within detect bbox as the preview anchor
                        wcx = detect_bbox["left"] + detect_bbox["width"] // 2
                        wcy = detect_bbox["top"] + detect_bbox["height"] // 2
                        tile_centers.sort(key=lambda p: (p[0] - wcx) ** 2 + (p[1] - wcy) ** 2)
                        tc_preview = tile_centers[0]
                        _, mon_cnts_preview, _ = find_monster_near(self.cap.capture, detect_bbox, tc_preview, self.cfg, mode="closest")
                        self.last_monster_contours = mon_cnts_preview
                except Exception:
                    # Keep previous overlay state on any error
                    pass

                # HP/combat state after overlay updates
                prev_combat = self.in_combat
                self.in_combat = self._hpbar_present()
                if self._last_combat_seen_ts is None and self.in_combat:
                    self._last_combat_seen_ts = time.time()
                if prev_combat != self.in_combat:
                    self._log(f"[Combat] {'ENTER' if self.in_combat else 'EXIT'} combat")
                    # If we just left combat, set a grace delay before searching again
                    if prev_combat and not self.in_combat:
                        # Clamp settings to a reasonable range [1, 50]
                        dmin = max(1.0, min(50.0, float(self.cfg.post_combat_delay_min_s)))
                        dmax = max(1.0, min(50.0, float(self.cfg.post_combat_delay_max_s)))
                        if dmax < dmin:
                            dmin, dmax = dmax, dmin
                        delay = random.uniform(dmin, dmax)
                        self._post_combat_delay_until = time.time() + delay
                        self._no_combat_since_ts = time.time()
                        self._attempted_attack_this_phase = False
                        self._log(f"[Combat] Exited combat; waiting {delay:.1f}s before searching")
                    elif self.in_combat:
                        # Reset on entering combat
                        self._post_combat_delay_until = None
                        self._no_combat_since_ts = None
                        self._attempted_attack_this_phase = False

                # Periodic debug summary
                if time.time() - self._last_debug_log_ts >= 1.0:
                    tiles_n = len(tile_centers) if tile_centers else 0
                    hp_txt = f"HP:{'Y' if self.in_combat else 'N'} mc={self.last_hpbar_match_count}"
                    self._log(f"[Detect] tiles={tiles_n} {hp_txt}")
                    self._last_debug_log_ts = time.time()

                # When in combat, don't click new monsters but keep scanning to update overlay/logs

                # Respect post-combat grace delay
                grace_active = False
                if self._post_combat_delay_until is not None:
                    if time.time() >= self._post_combat_delay_until:
                        self._post_combat_delay_until = None
                    else:
                        grace_active = True

                # Determine if we should attempt an attack in this no-combat phase
                allow_attack_now = (not self.in_combat) and (not grace_active) and (not self._attempted_attack_this_phase)
                ten_sec_check = False
                if self._no_combat_since_ts is not None and (time.time() - self._no_combat_since_ts) >= 10.0:
                    ten_sec_check = True

                # Sort tiles by proximity to detect_bbox center
                wcx = detect_bbox["left"] + detect_bbox["width"] // 2
                wcy = detect_bbox["top"] + detect_bbox["height"] // 2
                tile_centers.sort(key=lambda p: (p[0] - wcx) ** 2 + (p[1] - wcy) ** 2)

                found_click = False
                for tc in tile_centers:
                    if self._stop.is_set():
                        break
                    if self.in_combat or grace_active:
                        break
                    if not self.cfg.detect_monsters:
                        continue
                    if not allow_attack_now and not ten_sec_check:
                        # Skip clicking this loop; still update overlay contours via detection below
                        continue
                    pos, mon_cnts, roi_bbox = find_monster_near(self.cap.capture, detect_bbox, tc, self.cfg, mode="closest")
                    self.last_monster_contours = mon_cnts if self.cfg.debug_overlay else None
                    if mon_cnts:
                        import cv2
                        # choose contour "closest" in detector; here only click
                        chosen = max(mon_cnts, key=lambda c: cv2.contourArea(c))
                        if cv2.contourArea(chosen) < 10:
                            continue
                        safe_point = self._click_point_from_contour(chosen, roi_bbox)
                        if self._human_move_click(safe_point, detect_bbox):
                            self._human_pause(self.cfg.click_after_found_sleep, jitter=0.1)
                            self._attempted_attack_this_phase = True
                            self._log("[Attack] Clicked monster (one per no-combat phase)")
                            found_click = True
                            break
                    else:
                        # If enabled, dump a snapshot occasionally to help debugging
                        if getattr(self.cfg, "debug_save_snapshots", False):
                            now = time.time()
                            if now - self._last_debug_dump_ts >= 1.5:
                                base = dump_monster_debug(self.cap.capture, detect_bbox, tc, self.cfg)
                                if base:
                                    self._log(f"[Debug] Auto monster dump: {base}_*.png")
                                self._last_debug_dump_ts = now

                # No full-frame fallback: keep monster search strictly within radius around the tile

                if not found_click and not tile_centers:
                    self._idle_counter += 1
                    # Camera adjustment if not in combat for too long
                    if self.cfg.enable_cam_adjust and self.cfg.hpbar_detect_enabled and self.cfg.hpbar_roi is not None:
                        last_seen = self._last_combat_seen_ts or 0.0
                        if (time.time() - last_seen) >= self.cfg.combat_not_seen_timeout_s:
                            self._log(f"[Camera] No combat for >= {self.cfg.combat_not_seen_timeout_s:.0f}s; adjusting camera")
                            # Perform camera adjustments: up, down, right (configurable)
                            for k in self.cfg.cam_adjust_keys:
                                self._press_key(k, hold_s=self.cfg.cam_adjust_hold_s)
                                time.sleep(self.cfg.cam_adjust_gap_s)
                            # reset the timer so we don't spam
                            self._last_combat_seen_ts = time.time()
                    # Micro adjust periodically while idle
                    if (self._idle_counter % max(1, self.cfg.micro_adjust_every_loops)) == 0:
                        self._micro_adjust_camera()
                    if self._idle_counter > 20 and self.cfg.humanize_on:
                        self._human_pause(self._rand_between(0.4, 0.8))
                        self._idle_counter = 0
                else:
                    self._idle_counter = 0

                self._maybe_take_break()
                self._human_pause(self.cfg.scan_interval, jitter=self.cfg.scan_interval * 0.2)

        finally:
            self._running.clear()

    # ------------- Logging -------------
    def _log(self, msg: str):
        try:
            if self.log_callback:
                self.log_callback(msg)
            else:
                print(msg)
        except Exception:
            try:
                print(msg)
            except Exception:
                pass