#!/usr/bin/env python3
"""
Color Sampler Tool

Lets you sample on-screen colors by clicking. For each left-click:
- Captures a small patch around the click within the focused window (or primary screen)
- Computes mean RGB, median RGB, and min/max RGB
- Prints and logs the sample as JSON to outputs/color_samples_<ts>_<pid>.txt

Controls:
- Left click: take a sample
- Right click: finish and exit

Usage (PowerShell):
  & "C:/RSPS color bot v2/.venv/Scripts/python.exe" tools/color_sampler.py --window-title "Velador - Donikk" --radius 4

Tip: Take multiple samples for tile, monsters (different hues if multicolor), and HP bar.
"""
from __future__ import annotations

import json
import os
import sys
import time
from statistics import median
from typing import Dict, Tuple, List

import numpy as np

# Add project root to path for imports
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJ_ROOT = os.path.dirname(_THIS_DIR)
if _PROJ_ROOT not in sys.path:
    sys.path.insert(0, _PROJ_ROOT)

from rspsbot.core.capture import Capture


def clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


def sample_patch_rgb(frame_bgr, cx: int, cy: int, radius: int) -> Dict:
    h, w = frame_bgr.shape[:2]
    x0 = clamp(cx - radius, 0, w - 1)
    y0 = clamp(cy - radius, 0, h - 1)
    x1 = clamp(cx + radius, 0, w - 1)
    y1 = clamp(cy + radius, 0, h - 1)
    patch = frame_bgr[y0 : y1 + 1, x0 : x1 + 1]
    # BGR -> RGB
    b = patch[:, :, 0].astype(np.int32)
    g = patch[:, :, 1].astype(np.int32)
    r = patch[:, :, 2].astype(np.int32)
    mean_rgb = (int(r.mean()), int(g.mean()), int(b.mean()))
    med_rgb = (
        int(np.median(r)),
        int(np.median(g)),
        int(np.median(b)),
    )
    min_rgb = (int(r.min()), int(g.min()), int(b.min()))
    max_rgb = (int(r.max()), int(g.max()), int(b.max()))
    return {
        "mean_rgb": mean_rgb,
        "median_rgb": med_rgb,
        "min_rgb": min_rgb,
        "max_rgb": max_rgb,
        "bbox": [int(x0), int(y0), int(x1 - x0 + 1), int(y1 - y0 + 1)],
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Screen color sampler")
    ap.add_argument("--window-title", type=str, default="Velador - Donikk", help="Window title substring to focus")
    ap.add_argument("--radius", type=int, default=4, help="Patch radius in pixels (half-size)")
    args = ap.parse_args()

    cap = Capture()
    try:
        cap.focus_window(args.window_title)
    except Exception:
        pass

    bbox = cap.get_window_bbox()

    # Prepare output
    outdir = "outputs"
    try:
        os.makedirs(outdir, exist_ok=True)
    except Exception:
        pass
    ts = int(time.time())
    pid = os.getpid()
    out_path = os.path.join(outdir, f"color_samples_{ts}_{pid}.txt")
    f = open(out_path, "w", encoding="utf-8")
    print(f"[Sampler] Writing samples to: {out_path}")
    f.write(json.dumps({"header": {"window_bbox": bbox, "radius": args.radius}}) + "\n")
    f.flush()

    # Mouse clicks via pynput
    try:
        from pynput import mouse as pynput_mouse
    except Exception as e:
        print("[Sampler] pynput is required for click capture:", e, file=sys.stderr)
        sys.exit(1)

    done = False

    def on_click(x, y, button, pressed):
        nonlocal done
        if not pressed:
            return
        try:
            if str(button) == "Button.right":
                print("[Sampler] Finished by right-click")
                done = True
                return False
            if str(button) != "Button.left":
                return
            # Capture fresh frame of the whole window using a thread-local Capture (MSS is not thread-safe)
            from rspsbot.core.capture import Capture as _Cap
            cap_local = _Cap()
            bbox_curr = bbox  # use the static window bbox captured on the main thread
            frame = cap_local.capture(bbox_curr)
            cx = int(x - bbox_curr["left"])  # convert absolute → relative within captured frame
            cy = int(y - bbox_curr["top"])   # convert absolute → relative
            stats = sample_patch_rgb(frame, cx, cy, radius=max(1, int(args.radius)))
            # Save sample line
            line = {
                "ts": int(time.time() * 1000),
                "abs_xy": [int(x), int(y)],
                "rel_xy": [int(cx), int(cy)],
                "window_bbox": bbox_curr,
                **stats,
            }
            f.write(json.dumps(line) + "\n")
            f.flush()
            print("[Sampler] sample:", line)
        except Exception as e:
            print("[Sampler] error:", e, file=sys.stderr)

    listener = pynput_mouse.Listener(on_click=on_click)
    listener.daemon = True
    listener.start()

    try:
        while not done:
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            listener.stop()
        except Exception:
            pass
        f.close()
        print("[Sampler] Output:", out_path)


if __name__ == "__main__":
    main()
