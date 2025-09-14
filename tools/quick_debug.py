#!/usr/bin/env python3
"""
Quick Debug Harness for RSPS Color Bot

What it does
- Focuses the game window (best-effort)
- Optionally lets you set Search ROI and HP ROI interactively (two clicks each; right-click cancels)
- Captures N frames within the (single) Search ROI and runs:
  - Tile detection (centers)
  - Monster detection near the best tile (closest to center)
  - HP bar detection in HP ROI
- Saves annotated images per frame into outputs/
- Emits JSON Lines metrics for each frame into outputs/workspace_output_<ts>_<pid>.txt

This is ideal for tuning tolerances and scan radius/steps.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import math
from typing import Dict, Tuple, Optional

import cv2

# Ensure project root is on sys.path when running from tools/
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJ_ROOT = os.path.dirname(_THIS_DIR)
if _PROJ_ROOT not in sys.path:
    sys.path.insert(0, _PROJ_ROOT)

from rspsbot.core.config import BotConfig, ROI, ColorSpec
from rspsbot.core.bot import RSPSBot
from rspsbot.core.detector import (
    find_tile_centers,
    find_monster_near,
    find_hpbar_in_roi,
    dump_monster_debug,
)


def ensure_dir(path: str):
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass


def map_strength_to_tolerances(strength: int) -> Tuple[int, int, int, int]:
    """
    Map a UI-style strength slider (0..100) to ColorSpec tolerances, mirroring the GUI mapping:
    - tol_rgb = int(s * 0.5) capped [0..50]
    - tol_h   = int(s * 0.2) capped [0..20]
    - tol_s   = s capped [0..100]
    - tol_v   = s capped [0..100]
    """
    s = max(0, min(100, int(strength)))
    tol_rgb = min(50, int(s * 0.5))
    tol_h = min(20, int(s * 0.2))
    tol_s = s
    tol_v = s
    return tol_rgb, tol_h, tol_s, tol_v


def format_bbox(b: Optional[Dict]) -> str:
    if not b:
        return "{}"
    return f"{{L:{b['left']} T:{b['top']} W:{b['width']} H:{b['height']}}}"


def draw_circle(img, center_xy_abs: Tuple[int, int], bbox: Dict, color=(0, 255, 0), r: int = 4):
    try:
        x, y = center_xy_abs
        x0 = x - bbox["left"]
        y0 = y - bbox["top"]
        cv2.circle(img, (int(x0), int(y0)), r, color, -1)
    except Exception:
        pass


def draw_bbox(img, inner_bbox: Dict, outer_bbox: Dict, color=(255, 255, 0), thickness: int = 1):
    try:
        x = inner_bbox["left"] - outer_bbox["left"]
        y = inner_bbox["top"] - outer_bbox["top"]
        w = inner_bbox["width"]
        h = inner_bbox["height"]
        cv2.rectangle(img, (int(x), int(y)), (int(x + w), int(y + h)), color, thickness)
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description="Quick debug harness for RSPS Color Bot")
    ap.add_argument("--frames", type=int, default=30, help="Number of frames to sample")
    ap.add_argument("--sleep", type=float, default=0.15, help="Sleep between frames (s)")
    ap.add_argument("--window-title", type=str, default="Velador - Donikk", help="Game window title substring")
    ap.add_argument("--set-rois", action="store_true", help="Interactively set Search ROI and HP ROI before run")
    ap.add_argument("--outdir", type=str, default="outputs", help="Output directory for images and metrics")
    ap.add_argument("--step", type=int, default=2, help="Tile search step (subsample)")
    ap.add_argument("--monster-step", type=int, default=1, help="Monster scan step (subsample)")
    ap.add_argument("--radius", type=int, default=80, help="Around-tile search radius for monsters (px)")
    ap.add_argument("--tile-strength", type=int, default=50, help="Strength 0..100 for tile color tolerance")
    ap.add_argument("--monster-strength", type=int, default=50, help="Strength 0..100 for monster colors tolerance")
    ap.add_argument("--hp-strength", type=int, default=50, help="Strength 0..100 for HP bar color tolerance")
    ap.add_argument("--skip-hp", action="store_true", help="Skip HP ROI setup and HP detection entirely")
    ap.add_argument("--interactive-pick", action="store_true", help="Pick tile & monster colors from a screenshot; press Enter to start")
    # Optional explicit RGB overrides (R,G,B). --monster-rgb can be given multiple times.
    ap.add_argument("--tile-rgb", type=str, default=None, help="Tile RGB override, format: R,G,B")
    ap.add_argument("--monster-rgb", type=str, action="append", default=None, help="Monster RGB override(s), format: R,G,B (can repeat)")
    ap.add_argument("--hp-rgb", type=str, default=None, help="HP RGB override, format: R,G,B")
    ap.add_argument("--debug-snapshots", action="store_true", help="Also save per-frame monster ROI dumps")
    # Optional min-area overrides for tuning
    ap.add_argument("--monster-min-area", type=int, default=None, help="Override monster_min_area for contour filtering")
    ap.add_argument("--tile-min-area", type=int, default=None, help="Override tile_min_area for contour filtering")
    args = ap.parse_args()

    ensure_dir(args.outdir)

    # Build config mirroring GUI mapping
    cfg = BotConfig()
    cfg.window_title = args.window_title
    cfg.search_step = max(1, int(args.step))
    cfg.monster_scan_step = max(1, int(args.monster_step))
    cfg.around_tile_radius = max(4, int(args.radius))
    cfg.debug_output_dir = args.outdir
    cfg.debug_save_snapshots = bool(args.debug_snapshots)
    # Optional min-area overrides
    if args.monster_min_area is not None:
        try:
            cfg.monster_min_area = int(args.monster_min_area)
        except Exception:
            pass
    if args.tile_min_area is not None:
        try:
            cfg.tile_min_area = int(args.tile_min_area)
        except Exception:
            pass

    # Apply strength mappings to colors
    t_rgb, t_h, t_s, t_v = map_strength_to_tolerances(args.tile_strength)
    m_rgb, m_h, m_s, m_v = map_strength_to_tolerances(args.monster_strength)
    h_rgb, h_h, h_s, h_v = map_strength_to_tolerances(args.hp_strength)

    # Parse helpers
    def parse_rgb_str(s: Optional[str]):
        if not s:
            return None
        try:
            parts = [int(p.strip()) for p in s.split(",")]
            if len(parts) != 3:
                return None
            r, g, b = parts
            if not (0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255):
                return None
            return (r, g, b)
        except Exception:
            return None

    # Optional RGB overrides
    tile_rgb_override = parse_rgb_str(args.tile_rgb)
    if tile_rgb_override is not None:
        cfg.tile_color.rgb = tile_rgb_override

    hp_rgb_override = parse_rgb_str(args.hp_rgb)
    if hp_rgb_override is not None:
        cfg.hpbar_color.rgb = hp_rgb_override

    mons_overrides = []
    if args.monster_rgb:
        for s in (args.monster_rgb or []):
            val = parse_rgb_str(s)
            if val is not None:
                mons_overrides.append(val)
    if mons_overrides:
        cfg.monster_colors = [ColorSpec(rgb=rgb) for rgb in mons_overrides]

    # Apply tolerances after any RGB overrides
    cfg.tile_color.tol_rgb = t_rgb
    cfg.tile_color.tol_h = t_h
    cfg.tile_color.tol_s = t_s
    cfg.tile_color.tol_v = t_v

    for spec in cfg.monster_colors:
        spec.tol_rgb = m_rgb
        spec.tol_h = m_h
        spec.tol_s = m_s
        spec.tol_v = m_v

    cfg.hpbar_color.tol_rgb = h_rgb
    cfg.hpbar_color.tol_h = h_h
    cfg.hpbar_color.tol_s = h_s
    cfg.hpbar_color.tol_v = h_v

    bot = RSPSBot(cfg)

    # Optionally set ROIs interactively
    if args.set_rois or cfg.search_roi is None or (cfg.hpbar_roi is None and not args.skip_hp):
        try:
            # Always allow/require Search ROI when requested/missing
            if args.set_rois or cfg.search_roi is None:
                bot.set_search_roi_interactive()
            # Only set HP ROI if not skipping HP
            if not args.skip_hp and (args.set_rois or cfg.hpbar_roi is None):
                bot.set_hp_roi_interactive()
        except Exception as e:
            print("[QuickDebug] ROI interactive error:", e, file=sys.stderr)

    # Optional interactive screenshot-based color picking
    if args.interactive_pick:
        try:
            # Focus and capture current window frame
            try:
                bot.cap.focus_window(cfg.window_title)
            except Exception:
                pass
            bbox = bot.cap.get_window_bbox()
            frame_bgr = bot.cap.capture(bbox)

            import numpy as _np
            import cv2 as _cv2

            # Prepare display (scale down if too large)
            h, w = frame_bgr.shape[:2]
            max_dim = 1000
            scale = 1.0
            if max(h, w) > max_dim:
                scale = max_dim / float(max(h, w))
                disp = _cv2.resize(frame_bgr, (int(w * scale), int(h * scale)), interpolation=_cv2.INTER_AREA)
            else:
                disp = frame_bgr.copy()

            # State
            mode = "tile"  # tile → monster
            picks_tile: list[tuple[int, int, int]] = []
            picks_mon: list[tuple[int, int, int]] = []
            last_rgb = None

            def draw_overlay(img):
                try:
                    txt1 = f"Mode: {mode.upper()} | Tile picks: {len(picks_tile)} | Monster picks: {len(picks_mon)}"
                    _cv2.putText(img, txt1, (6, 18), _cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, _cv2.LINE_AA)
                    txt2 = "Left-click to add color | T=Tile, M=Monster, C=Clear mode, Enter=Continue, Esc=Cancel"
                    _cv2.putText(img, txt2, (6, 40), _cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1, _cv2.LINE_AA)
                    if last_rgb is not None:
                        r, g, b = last_rgb
                        _cv2.rectangle(img, (6, 50), (60, 80), (int(b), int(g), int(r)), -1)
                        _cv2.putText(img, f"{(r,g,b)}", (66, 72), _cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1, _cv2.LINE_AA)
                except Exception:
                    pass

            disp_base = disp.copy()

            def on_mouse(event, x, y, flags, param):
                nonlocal disp, last_rgb
                if event == _cv2.EVENT_LBUTTONDOWN:
                    # Map back to original frame coords
                    ox = int(x / scale)
                    oy = int(y / scale)
                    ox = max(0, min(w - 1, ox))
                    oy = max(0, min(h - 1, oy))
                    b, g, r = frame_bgr[oy, ox]
                    rgb = (int(r), int(g), int(b))
                    last_rgb = rgb
                    if mode == "tile":
                        picks_tile.append(rgb)
                    else:
                        picks_mon.append(rgb)
                    # redraw overlay
                    disp = disp_base.copy()
                    draw_overlay(disp)

            _cv2.namedWindow("Pick Colors", _cv2.WINDOW_AUTOSIZE)
            _cv2.setMouseCallback("Pick Colors", on_mouse)
            disp = disp_base.copy()
            draw_overlay(disp)

            while True:
                _cv2.imshow("Pick Colors", disp)
                key = _cv2.waitKey(30) & 0xFF
                if key in (13, 10):  # Enter
                    break
                if key in (27, ord('q')):  # Esc or q
                    break
                if key in (ord('t'), ord('T')):
                    mode = "tile"
                    disp = disp_base.copy(); draw_overlay(disp)
                if key in (ord('m'), ord('M')):
                    mode = "monster"
                    disp = disp_base.copy(); draw_overlay(disp)
                if key in (ord('c'), ord('C')):
                    if mode == "tile":
                        picks_tile.clear()
                    else:
                        picks_mon.clear()
                    disp = disp_base.copy(); draw_overlay(disp)

            _cv2.destroyWindow("Pick Colors")

            # Apply picks if present
            if picks_tile:
                # Simple: use median RGB across picks
                rs = sorted(p[0] for p in picks_tile)
                gs = sorted(p[1] for p in picks_tile)
                bs = sorted(p[2] for p in picks_tile)
                cfg.tile_color.rgb = (rs[len(rs)//2], gs[len(gs)//2], bs[len(bs)//2])
            if picks_mon:
                # Unique picks (cap to 8)
                uniq = []
                seen = set()
                for p in picks_mon:
                    if p not in seen:
                        uniq.append(p); seen.add(p)
                from rspsbot.core.config import ColorSpec as _CS
                cfg.monster_colors = [_CS(rgb=rgb) for rgb in uniq[:8]]

            print("[QuickDebug] Picks:", {"tile": getattr(cfg.tile_color, 'rgb', None), "monsters": [list(s.rgb) for s in cfg.monster_colors]})
        except Exception as e:
            print("[QuickDebug] Interactive pick error:", e, file=sys.stderr)

    # Attempt to focus window
    try:
        bot.cap.focus_window(cfg.window_title)
    except Exception:
        pass

    # Prepare metrics file
    ts = int(time.time())
    pid = os.getpid()
    metrics_path = os.path.join(args.outdir, f"workspace_output_{ts}_{pid}.txt")
    print(f"[QuickDebug] Writing metrics to: {metrics_path}")
    fout = open(metrics_path, "w", encoding="utf-8")

    header = {
        "ts": ts,
        "window_title": cfg.window_title,
        "search_step": cfg.search_step,
        "monster_scan_step": cfg.monster_scan_step,
        "around_tile_radius": cfg.around_tile_radius,
        "tile_tol": [cfg.tile_color.tol_rgb, cfg.tile_color.tol_h, cfg.tile_color.tol_s, cfg.tile_color.tol_v],
        "monster_tol": [m_rgb, m_h, m_s, m_v],
        "hp_tol": [cfg.hpbar_color.tol_rgb, cfg.hpbar_color.tol_h, cfg.hpbar_color.tol_s, cfg.hpbar_color.tol_v],
        "tile_rgb": list(cfg.tile_color.rgb),
        "monster_rgbs": [list(s.rgb) for s in cfg.monster_colors],
        "hp_rgb": list(cfg.hpbar_color.rgb),
        "skip_hp": bool(args.skip_hp),
        "monster_min_area": cfg.monster_min_area,
        "tile_min_area": cfg.tile_min_area,
    }
    fout.write(json.dumps({"header": header}) + "\n")
    fout.flush()

    frames = int(args.frames)
    successes = 0
    tiles_total = 0
    mons_total = 0
    hp_seen_total = 0

    for i in range(frames):
        t_loop = time.time()
        base_bbox = bot.cap.get_window_bbox()
        detect_bbox = bot._get_detect_bbox(base_bbox)

        # capture
        t0 = time.time()
        frame = bot.cap.capture(detect_bbox)
        t_cap = (time.time() - t0) * 1000.0

        # tiles
        t1 = time.time()
        tile_centers, _tile_cnts = find_tile_centers(frame, detect_bbox, cfg)
        t_tiles = (time.time() - t1) * 1000.0
        tiles_n = len(tile_centers) if tile_centers else 0
        tiles_total += tiles_n

        # choose best tile (closest to center of detect_bbox)
        chosen_tile = None
        if tile_centers:
            wcx = detect_bbox["left"] + detect_bbox["width"] // 2
            wcy = detect_bbox["top"] + detect_bbox["height"] // 2
            tile_centers.sort(key=lambda p: (p[0] - wcx) ** 2 + (p[1] - wcy) ** 2)
            chosen_tile = tile_centers[0]

        # hp bar
        t2 = time.time()
        hp_present = False
        hp_matches = 0
        hp_cnts = None
        if not args.skip_hp and cfg.hpbar_roi is not None:
            hp_roi = {"left": cfg.hpbar_roi.left, "top": cfg.hpbar_roi.top, "width": cfg.hpbar_roi.width, "height": cfg.hpbar_roi.height}
            try:
                hp_present, hp_cnts, hp_matches = find_hpbar_in_roi(bot.cap.capture, hp_roi, cfg)
            except Exception:
                hp_present, hp_cnts, hp_matches = False, None, 0
        t_hp = (time.time() - t2) * 1000.0 if not args.skip_hp else 0.0
        if hp_present:
            hp_seen_total += 1

    # monster near tile
        t3 = time.time()
        mons_cnt = 0
        mons_found = False
        mons_roi: Optional[Dict] = None
        mons_pt: Optional[Tuple[int, int]] = None
        if chosen_tile is not None:
            pt, mon_cnts, roi_bbox = find_monster_near(bot.cap.capture, detect_bbox, chosen_tile, cfg, mode="closest")
            mons_pt = pt
            mons_cnt = len(mon_cnts) if mon_cnts else 0
            mons_found = bool(mon_cnts)
            mons_roi = roi_bbox
            # Optional: dump mask snapshot for the chosen tile ROI to inspect why monsters may not be detected
            if args.debug_snapshots:
                try:
                    base = dump_monster_debug(bot.cap.capture, detect_bbox, chosen_tile, cfg)
                    if base:
                        print(f"[QuickDebug] Monster ROI dump: {base}_*.png")
                except Exception as e:
                    print("[QuickDebug] Dump error:", e, file=sys.stderr)
        t_mon = (time.time() - t3) * 1000.0
        mons_total += mons_cnt

        if mons_found:
            successes += 1

        # annotate
        vis = frame.copy()
        # draw all tile centers
        for c in tile_centers or []:
            draw_circle(vis, c, detect_bbox, color=(0, 200, 0), r=3)
        if chosen_tile is not None:
            draw_circle(vis, chosen_tile, detect_bbox, color=(0, 255, 255), r=5)
        # draw monster ROI around tile
        if mons_roi:
            draw_bbox(vis, mons_roi, detect_bbox, color=(0, 255, 255), thickness=1)
        # annotate text
        try:
            hp_txt = '-' if args.skip_hp else ('Y' if hp_present else 'N')
            txt = f"i={i} tiles={tiles_n} mons={mons_cnt} hp={hp_txt} ms:[cap={t_cap:.1f},tile={t_tiles:.1f},hp={t_hp:.1f},mon={t_mon:.1f}]"
            cv2.putText(vis, txt, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        except Exception:
            pass

        # save image
        tsf = int(time.time() * 1000)
        img_path = os.path.join(args.outdir, f"debug_{tsf}_{i:03d}.png")
        try:
            cv2.imwrite(img_path, vis)
        except Exception:
            pass

        # metrics line
        line = {
            "frame": i,
            "ts": tsf,
            "detect_bbox": detect_bbox,
            "tiles_n": tiles_n,
            "hp_present": hp_present,
            "hp_matches": hp_matches,
            "monster_cnt": mons_cnt,
            "monster_found": mons_found,
            "monster_roi": mons_roi,
            "monster_pt": mons_pt,
            "timings_ms": {
                "capture": round(t_cap, 2),
                "tiles": round(t_tiles, 2),
                "hp": round(t_hp, 2),
                "monster": round(t_mon, 2),
                "frame_total": round((time.time() - t_loop) * 1000.0, 2),
            },
            "out_image": img_path,
        }
        fout.write(json.dumps(line) + "\n")
        fout.flush()

        time.sleep(max(0.0, float(args.sleep)))

    # summary
    summary = {
        "frames": frames,
        "tiles_avg": round(tiles_total / max(1, frames), 2),
        "monster_avg": round(mons_total / max(1, frames), 2),
        "monster_found_frac": round(successes / max(1, frames), 3),
        "hp_seen_frac": round(hp_seen_total / max(1, frames), 3),
    }
    fout.write(json.dumps({"summary": summary}) + "\n")
    fout.close()

    print("[QuickDebug] Summary:", summary)
    print("[QuickDebug] Done. Annotated frames in:", args.outdir)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[QuickDebug] Interrupted")
        sys.exit(1)
