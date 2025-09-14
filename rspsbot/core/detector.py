from typing import List, Tuple, Dict
import cv2
import random
import math
import os
import time
from ..core.config import BotConfig
from ..utils.colors import build_mask
from ..utils.colors_multi import build_mask_multi


def contours_to_screen_points(contours, bbox: Dict, step: int) -> List[Tuple[int, int]]:
    """
    Convert contour centers (centroids) to absolute screen coordinates.
    'step' is the subsampling factor used during masking.
    """
    pts: List[Tuple[int, int]] = []
    if not contours:
        return pts
    left, top = bbox["left"], bbox["top"]
    for cnt in contours:
        M = cv2.moments(cnt)
        if M["m00"] == 0:
            x, y, w, h = cv2.boundingRect(cnt)
            cx_small, cy_small = x + w // 2, y + h // 2
        else:
            cx_small = int(M["m10"] / M["m00"])
            cy_small = int(M["m01"] / M["m00"])
        pts.append((left + cx_small * step, top + cy_small * step))
    return pts


def find_tile_centers(frame_bgr, bbox: Dict, cfg: BotConfig):
    """
    Find tile contours in frame_bgr (subsampled with cfg.search_step) and return their centers in screen coords.
    """
    _, contours = build_mask(
        frame_bgr,
        cfg.tile_color,
        cfg.search_step,
        cfg.use_precise_mode,
        cfg.tile_min_area,
    )
    return contours_to_screen_points(contours, bbox, cfg.search_step), contours


def _closest_contour_to_point(contours, target_xy_small: Tuple[float, float]):
    """
    Choose contour with centroid closest to target in 'small'/step-coords.
    """
    if not contours:
        return None
    best = None
    best_d2 = None
    for c in contours:
        M = cv2.moments(c)
        if M["m00"] == 0:
            continue
        cx = M["m10"] / M["m00"]
        cy = M["m01"] / M["m00"]
        dx = cx - target_xy_small[0]
        dy = cy - target_xy_small[1]
        d2 = dx * dx + dy * dy
        if best is None or d2 < best_d2:
            best = c
            best_d2 = d2
    if best is not None:
        return best
    return max(contours, key=lambda c: cv2.contourArea(c))


def find_monster_near(
    capture_fn,
    base_bbox: Dict,
    center: Tuple[int, int],
    cfg: BotConfig,
    mode: str = "closest",  # "random" | "closest" | "largest"
):
    """
    Search for monster within a ROI around 'center':
    - ROI = box with cfg.around_tile_radius within base_bbox.
    - Mask = OR over cfg.monster_colors (N colors).
    - If nothing found: widen tolerances and force step=1; optionally try full fallback over base_bbox.
    """
    left, top, width, height = base_bbox["left"], base_bbox["top"], base_bbox["width"], base_bbox["height"]
    cx, cy = center
    r = cfg.around_tile_radius

    x0 = max(left, cx - r)
    y0 = max(top, cy - r)
    x1 = min(left + width, cx + r)
    y1 = min(top + height, cy + r)

    roi_bbox = {"left": x0, "top": y0, "width": x1 - x0, "height": y1 - y0}
    if roi_bbox["width"] <= 0 or roi_bbox["height"] <= 0:
        return None, None, roi_bbox

    frame_bgr = capture_fn(roi_bbox)
    step = max(1, int(getattr(cfg, "monster_scan_step", 1)) or 1)
    used_step = step

    # 1) Try with configured step and tolerances
    _, contours = build_mask_multi(
        frame_bgr,
        cfg.monster_colors,
        step=step,
        precise=True,
        min_area=cfg.monster_min_area,
        cfg=cfg,
    )

    # 2) Adaptive retry: widen tolerances and force step=1
    if not contours:
        widened_specs = []
        for spec in cfg.monster_colors:
            new_spec = type(spec)(
                rgb=spec.rgb,
                tol_rgb=min(60, int(spec.tol_rgb) + 12),
                use_hsv=spec.use_hsv,
                tol_h=min(30, int(spec.tol_h) + 6),
                tol_s=min(120, int(spec.tol_s) + 25),
                tol_v=min(120, int(spec.tol_v) + 25),
            )
            widened_specs.append(new_spec)
        _, contours = build_mask_multi(
            frame_bgr,
            widened_specs,
            step=1,
            precise=True,
            min_area=max(5, int(cfg.monster_min_area * 0.7)),
            cfg=cfg,
        )
        used_step = 1

    # 3) Optional full fallback over entire detect bbox
    if not contours and getattr(cfg, "enable_monster_full_fallback", False):
        frame_full = capture_fn(base_bbox)
        fb_step = 1
        _, fb_contours = build_mask_multi(
            frame_full,
            cfg.monster_colors,
            step=fb_step,
            precise=True,
            min_area=max(5, int(cfg.monster_min_area * 0.7)),
            cfg=cfg,
        )
        if fb_contours:
            if mode == "random":
                chosen = random.choice(fb_contours)
            elif mode == "largest":
                chosen = max(fb_contours, key=lambda c: cv2.contourArea(c))
            else:
                tcx_small = (cx - base_bbox["left"]) / fb_step
                tcy_small = (cy - base_bbox["top"]) / fb_step
                chosen = _closest_contour_to_point(fb_contours, (tcx_small, tcy_small))
            pts = contours_to_screen_points([chosen], base_bbox, fb_step)
            return (pts[0] if pts else None), fb_contours, base_bbox

    if not contours:
        return None, None, roi_bbox

    if mode == "random":
        chosen = random.choice(contours)
    elif mode == "largest":
        chosen = max(contours, key=lambda c: cv2.contourArea(c))
    else:
        tcx_small = (cx - roi_bbox["left"]) / used_step
        tcy_small = (cy - roi_bbox["top"]) / used_step
        chosen = _closest_contour_to_point(contours, (tcx_small, tcy_small))

    pts = contours_to_screen_points([chosen], roi_bbox, used_step)
    return (pts[0] if pts else None), contours, roi_bbox


def find_extra_monster_centers(frame_bgr, bbox: Dict, cfg: BotConfig):
    """
    Extra helper (optional for overlay): detect extra_monster_color in the full frame.
    """
    _, contours = build_mask(
        frame_bgr,
        cfg.extra_monster_color,
        cfg.search_step,
        True,
        cfg.monster_min_area,
    )
    return contours_to_screen_points(contours, bbox, cfg.search_step), contours


def find_hpbar_in_roi(capture_fn, hp_roi: Dict, cfg: BotConfig):
    """
    HP-bar detection in fixed ROI; present=True if contour-area or pixelcount threshold is met.
    """
    if hp_roi is None or hp_roi.get("width", 0) <= 0 or hp_roi.get("height", 0) <= 0:
        return False, None, 0

    frame_bgr = capture_fn(hp_roi)
    mask, contours = build_mask(
        frame_bgr,
        cfg.hpbar_color,
        step=1,
        precise=True,
        min_area=cfg.hpbar_min_area,
    )
    match_count = int((mask > 0).sum()) if mask is not None else 0
    present = bool(contours) or (match_count >= cfg.hpbar_min_pixel_matches)
    return present, contours, match_count


def dump_monster_debug(capture_fn, base_bbox: Dict, center: Tuple[int, int], cfg: BotConfig) -> str:
    """
    Save diagnostic images for monster detection around a tile center:
    - ROI frame (BGR)
    - OR mask for monster colors
    - Overlay with contours
    Returns the base path (without extensions) of the dump files.
    """
    out_dir = getattr(cfg, "debug_output_dir", "outputs") or "outputs"
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass
    cx, cy = center
    r = cfg.around_tile_radius
    x0 = max(base_bbox["left"], cx - r)
    y0 = max(base_bbox["top"], cy - r)
    x1 = min(base_bbox["left"] + base_bbox["width"], cx + r)
    y1 = min(base_bbox["top"] + base_bbox["height"], cy + r)
    roi_bbox = {"left": x0, "top": y0, "width": max(0, x1 - x0), "height": max(0, y1 - y0)}
    if roi_bbox["width"] <= 0 or roi_bbox["height"] <= 0:
        return ""
    frame_bgr = capture_fn(roi_bbox)
    step = max(1, int(getattr(cfg, "monster_scan_step", 1)) or 1)
    mask_or, contours = build_mask_multi(frame_bgr, cfg.monster_colors, step=step, precise=True, min_area=cfg.monster_min_area, cfg=cfg)
    # Visual overlay
    vis = frame_bgr.copy()
    try:
        if contours:
            cv2.drawContours(vis, contours, -1, (255, 255, 0), 2)
    except Exception:
        pass
    ts = int(time.time())
    base = os.path.join(out_dir, f"monster_debug_{ts}_{x0}_{y0}")
    try:
        cv2.imwrite(base + "_roi.png", frame_bgr)
        cv2.imwrite(base + "_vis.png", vis)
        # Upscale mask for readability
        if mask_or is not None:
            m = mask_or
            if step > 1:
                m = cv2.resize(m, (frame_bgr.shape[1], frame_bgr.shape[0]), interpolation=cv2.INTER_NEAREST)
            cv2.imwrite(base + "_mask.png", m)
    except Exception:
        pass
    return base