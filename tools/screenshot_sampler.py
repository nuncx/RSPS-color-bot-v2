#!/usr/bin/env python3
"""
Guided Screenshot Sampler

Simpler workflow:
- Captures one screenshot of the game window
- Step 1: Click tile colors (one or more), then Next
- Step 2: Click monster colors (one or more), then Next
- Step 3: Click HP bar color(s) (usually one), then Done

Saves a JSON with all selections and prints a ready-to-run command for tools/quick_debug.py

Usage (PowerShell):
  & "C:/RSPS color bot v2/.venv/Scripts/python.exe" tools/screenshot_sampler.py --window-title "Velador - Donikk"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import List, Tuple, Dict

import cv2
import tkinter as tk
from PIL import Image, ImageTk

# Ensure project root on path
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJ_ROOT = os.path.dirname(_THIS_DIR)
if _PROJ_ROOT not in sys.path:
    sys.path.insert(0, _PROJ_ROOT)

from rspsbot.core.capture import Capture


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    r, g, b = rgb
    return f"#{r:02x}{g:02x}{b:02x}"


class SamplerApp:
    def __init__(self, img_bgr, window_bbox: Dict, out_path: str):
        self.window_bbox = window_bbox
        self.out_path = out_path
        # Work on RGB for display, but read from original BGR for precise values
        self.img_bgr = img_bgr
        self.img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)

        # Tk UI
        self.root = tk.Tk()
        self.root.title("Screenshot Sampler")
        self.root.attributes("-topmost", True)

        # Steps definition
        self.steps = [
            ("tile", "Step 1/3: Click TILE colors (one or more). Then press Next."),
            ("monster", "Step 2/3: Click MONSTER colors (one or more). Then press Next."),
            ("hp", "Step 3/3: Click HP bar color(s). Then press Done."),
        ]
        self.step_idx = 0
        self.samples: Dict[str, List[Dict]] = {"tile": [], "monster": [], "hp": []}

        # Layout
        self.top_frame = tk.Frame(self.root)
        self.top_frame.pack(fill="x", padx=8, pady=6)
        self.lbl = tk.Label(self.top_frame, text=self.steps[self.step_idx][1])
        self.lbl.pack(side="left", anchor="w")

        self.btn_undo = tk.Button(self.top_frame, text="Undo", command=self.undo_last)
        self.btn_undo.pack(side="right", padx=4)
        self.btn_clear = tk.Button(self.top_frame, text="Clear", command=self.clear_step)
        self.btn_clear.pack(side="right", padx=4)
        self.btn_next = tk.Button(self.top_frame, text="Next", command=self.next_step)
        self.btn_next.pack(side="right", padx=4)

        # Image & canvas
        self.scale_factor = self.compute_scale(self.img_rgb.shape[1], self.img_rgb.shape[0])
        disp_w = int(self.img_rgb.shape[1] * self.scale_factor)
        disp_h = int(self.img_rgb.shape[0] * self.scale_factor)
        pil_img = Image.fromarray(cv2.resize(self.img_rgb, (disp_w, disp_h), interpolation=cv2.INTER_AREA))
        self.photo = ImageTk.PhotoImage(pil_img)
        self.canvas = tk.Canvas(self.root, width=disp_w, height=disp_h)
        self.canvas.pack()
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.photo)

        # Status bar
        self.status = tk.Label(self.root, text="Move mouse to preview color")
        self.status.pack(fill="x", padx=8, pady=6)

        # Swatches list
        self.swatch_frame = tk.Frame(self.root)
        self.swatch_frame.pack(fill="x", padx=8, pady=6)
        self.swatch_labels: List[tk.Label] = []
        self.refresh_swatches()

        # Events
        self.canvas.bind("<Motion>", self.on_move)
        self.canvas.bind("<Button-1>", self.on_click)
        self.root.bind("<Return>", lambda e: self.next_step())
        self.root.bind("<Escape>", lambda e: self.finish(cancel=True))

    def compute_scale(self, w: int, h: int, max_size: int = 1100) -> float:
        if w <= max_size and h <= max_size:
            return 1.0
        return min(max_size / float(w), max_size / float(h))

    def current_key(self) -> str:
        return self.steps[self.step_idx][0]

    def on_move(self, evt):
        x = int(evt.x / self.scale_factor)
        y = int(evt.y / self.scale_factor)
        if 0 <= x < self.img_bgr.shape[1] and 0 <= y < self.img_bgr.shape[0]:
            b, g, r = self.img_bgr[y, x]
            self.status.config(text=f"{self.steps[self.step_idx][1]}  |  Hover RGB: ({int(r)}, {int(g)}, {int(b)})")

    def on_click(self, evt):
        x = int(evt.x / self.scale_factor)
        y = int(evt.y / self.scale_factor)
        if 0 <= x < self.img_bgr.shape[1] and 0 <= y < self.img_bgr.shape[0]:
            b, g, r = self.img_bgr[y, x]
            rgb = (int(r), int(g), int(b))
            self.samples[self.current_key()].append({
                "xy": [x, y],
                "rgb": list(rgb),
            })
            self.draw_marker(evt.x, evt.y, rgb)
            self.refresh_swatches()

    def draw_marker(self, disp_x: int, disp_y: int, rgb: Tuple[int, int, int]):
        r = 4
        col = rgb_to_hex(rgb)
        self.canvas.create_oval(disp_x - r, disp_y - r, disp_x + r, disp_y + r, outline=col, fill=col)

    def refresh_swatches(self):
        for w in self.swatch_labels:
            try:
                w.destroy()
            except Exception:
                pass
        self.swatch_labels = []
        key = self.current_key()
        lbl = tk.Label(self.swatch_frame, text=f"Selected {key} colors:")
        lbl.pack(side="left", padx=(0, 10))
        self.swatch_labels.append(lbl)
        for s in self.samples[key]:
            rgb = tuple(s["rgb"])  # type: ignore
            box = tk.Label(self.swatch_frame, width=4, height=2, bg=rgb_to_hex(rgb), relief="groove")
            box.pack(side="left", padx=3)
            self.swatch_labels.append(box)

    def undo_last(self):
        key = self.current_key()
        if self.samples[key]:
            self.samples[key].pop()
            self.refresh_swatches()

    def clear_step(self):
        key = self.current_key()
        self.samples[key].clear()
        self.refresh_swatches()

    def next_step(self):
        # Require at least one sample for tile and monster; hp can be 1+ but also require at least one
        key = self.current_key()
        if not self.samples[key]:
            # brief feedback
            self.status.config(text=f"Please click at least one {key} color before continuing.")
            return
        if self.step_idx < len(self.steps) - 1:
            self.step_idx += 1
            self.lbl.config(text=self.steps[self.step_idx][1])
            self.refresh_swatches()
            return
        # Finish
        self.finish(cancel=False)

    def finish(self, cancel: bool):
        if cancel:
            print("[Sampler] Cancelled.")
            self.root.destroy()
            return
        # Build output
        data = {
            "header": {
                "ts": int(time.time()),
                "window_bbox": self.window_bbox,
                "image_size": [int(self.img_bgr.shape[1]), int(self.img_bgr.shape[0])],
            },
            "tile_colors": [s["rgb"] for s in self.samples["tile"]],
            "monster_colors": [s["rgb"] for s in self.samples["monster"]],
            "hp_colors": [s["rgb"] for s in self.samples["hp"]],
            "clicks": self.samples,
        }
        try:
            os.makedirs(os.path.dirname(self.out_path), exist_ok=True)
        except Exception:
            pass
        with open(self.out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print("[Sampler] Saved:", self.out_path)

        # Print a suggested quick_debug command
        def fmt_rgb(rgb):
            return ",".join(str(int(x)) for x in rgb)
        tiles = [tuple(c) for c in data["tile_colors"]]
        mons = [tuple(c) for c in data["monster_colors"]]
        hps = [tuple(c) for c in data["hp_colors"]]
        tile_arg = f" --tile-rgb {fmt_rgb(tiles[0])}" if tiles else ""
        mon_args = "".join([f" --monster-rgb {fmt_rgb(m)}" for m in mons])
        hp_arg = f" --hp-rgb {fmt_rgb(hps[0])}" if hps else ""
        suggest = (
            f"& \"C:/RSPS color bot v2/.venv/Scripts/python.exe\" tools/quick_debug.py"
            f" --frames 60 --sleep 0.12 --set-rois{tile_arg}{mon_args}{hp_arg}"
            f" --tile-strength 55 --monster-strength 60 --hp-strength 45 --radius 80"
        )
        print("[Sampler] Try quick debug with:")
        print(suggest)

        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    ap = argparse.ArgumentParser(description="Guided screenshot sampler for tile/monster/HP colors")
    ap.add_argument("--window-title", type=str, default="Velador - Donikk", help="Game window title substring")
    ap.add_argument("--outdir", type=str, default="outputs", help="Output directory for JSON results")
    args = ap.parse_args()

    cap = Capture()
    try:
        cap.focus_window(args.window_title)
    except Exception:
        pass
    bbox = cap.get_window_bbox()
    frame = cap.capture(bbox)

    ts = int(time.time())
    pid = os.getpid()
    out_path = os.path.join(args.outdir, f"screenshot_samples_{ts}_{pid}.json")
    app = SamplerApp(frame, bbox, out_path)
    app.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[Sampler] Interrupted")
        sys.exit(1)
