from typing import List, Tuple, Optional, Dict
import cv2
import random

from .config import BotConfig
from .colors import build_mask, build_mask_multi


def contours_to_screen_points(contours, bbox: Dict, step: int) -> List[Tuple[int, int]]:
    """
    Converteer contour-centers (centroids) naar absolute schermcoördinaten.
    'step' is de subsampling-factor die bij het maskeren werd gebruikt.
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
    Vind tile-contours in frame_bgr (subsampled met cfg.search_step) en geef hun centers in schermcoords terug.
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
    Kies contour met centroid het dichtst bij target in 'small'/step-coords.
    """
    import math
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
    Zoek monster binnen een ROI rondom 'center':
    - ROI = box met cfg.around_tile_radius binnen base_bbox.
    - Mask = OR over cfg.monster_colors (N kleuren).
    - mode:
        - "random": kies willekeurig een contour uit de matchende set
        - "closest": kies contour met centroid het dichtst bij tile
        - "largest": kies grootste contour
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
    step = max(1, cfg.search_step // 2)

    # OR over meerdere monsterkleuren
    _, contours = build_mask_multi(
        frame_bgr,
        cfg.monster_colors,
        step=step,
        precise=True,
        min_area=cfg.monster_min_area,
    )

    if not contours:
        return None, contours, roi_bbox

    if mode == "random":
        chosen = random.choice(contours)
    elif mode == "largest":
        chosen = max(contours, key=lambda c: cv2.contourArea(c))
    else:
        tcx_small = (cx - roi_bbox["left"]) / step
        tcy_small = (cy - roi_bbox["top"]) / step
        chosen = _closest_contour_to_point(contours, (tcx_small, tcy_small))

    pts = contours_to_screen_points([chosen], roi_bbox, step)
    return (pts[0] if pts else None), contours, roi_bbox


def find_extra_monster_centers(frame_bgr, bbox: Dict, cfg: BotConfig):
    """
    Extra helper (optioneel voor overlay): detecteer extra_monster_color in het volledige frame.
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
    HP-bar detectie in vaste ROI; present=True als contour-area of pixelcount drempel haalt.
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
    import numpy as np
    match_count = int((mask > 0).sum()) if mask is not None else 0
    present = bool(contours) or (match_count >= cfg.hpbar_min_pixel_matches)
    return present, contours, match_count
