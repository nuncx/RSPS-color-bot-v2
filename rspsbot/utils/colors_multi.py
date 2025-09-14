import cv2
import numpy as np
from typing import List
from ..core.config import ColorSpec, BotConfig
from .colors import build_mask

def build_mask_multi(img_bgr, specs: List[ColorSpec], step: int, precise: bool, min_area: int, cfg: BotConfig = None):
    """
    OR combination of multiple ColorSpecs → one mask + contours.
    When cfg provided, apply advanced gating:
    - monster_sat_min / monster_val_min: gate by S/V channels
    - monster_exclude_tile_color: subtract dilated tile mask
    - monster_use_lab_assist: combine with Lab deltaE threshold
    - monster_morph_*: morphology iterations
    """
    if not specs:
        h, w = img_bgr.shape[:2]
        out_h = h if step <= 1 else (h // step)
        out_w = w if step <= 1 else (w // step)
        return np.zeros((out_h, out_w), dtype=np.uint8), None

    # Start with 0-mask and OR per color
    mask_or = None
    for spec in specs:
        m, _ = build_mask(img_bgr, spec, step, precise, min_area=0)
        mask_or = m if mask_or is None else cv2.bitwise_or(mask_or, m)

    # Optional HSV gating and tile exclusion
    if cfg is not None:
        try:
            # S/V gating to suppress gray/dark noise
            if int(getattr(cfg, "monster_sat_min", 0)) > 0 or int(getattr(cfg, "monster_val_min", 0)) > 0:
                small = img_bgr[::step, ::step] if step > 1 else img_bgr
                hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                s = hsv[:, :, 1]
                v = hsv[:, :, 2]
                s_ok = (s >= int(cfg.monster_sat_min)) if int(cfg.monster_sat_min) > 0 else np.ones_like(s, dtype=np.uint8)
                v_ok = (v >= int(cfg.monster_val_min)) if int(cfg.monster_val_min) > 0 else np.ones_like(v, dtype=np.uint8)
                gate = cv2.bitwise_and(s_ok.astype(np.uint8)*255, v_ok.astype(np.uint8)*255)
                mask_or = cv2.bitwise_and(mask_or, gate)

            # Exclude tile color region
            if bool(getattr(cfg, "monster_exclude_tile_color", False)):
                from .colors import build_mask as _bm
                tile_mask, _ = _bm(img_bgr, getattr(cfg, "tile_color"), step, True, min_area=0)
                if int(getattr(cfg, "monster_exclude_tile_dilate", 0)) > 0:
                    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
                    tile_mask = cv2.dilate(tile_mask, k, iterations=int(cfg.monster_exclude_tile_dilate))
                inv = cv2.bitwise_not(tile_mask)
                mask_or = cv2.bitwise_and(mask_or, inv)

            # Optional Lab-assist: add additional mask for pixels close in Lab to monster colors
            if bool(getattr(cfg, "monster_use_lab_assist", False)) and specs:
                small = img_bgr[::step, ::step] if step > 1 else img_bgr
                lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
                # Build a union of thresholds around each spec in Lab space
                lab_union = None
                for spec in specs:
                    # Convert RGB target to Lab via a small swatch
                    r, g, b = spec.rgb
                    sw = np.uint8([[[b, g, r]]])
                    tgt_lab = cv2.cvtColor(sw, cv2.COLOR_BGR2LAB)[0, 0].astype(np.int16)
                    # Compute DeltaE (CIE76 approximation)
                    diff = lab.astype(np.int16) - tgt_lab[None, None, :]
                    dE = np.sqrt((diff[:, :, 0]**2) + (diff[:, :, 1]**2) + (diff[:, :, 2]**2)).astype(np.float32)
                    thr = float(getattr(cfg, "monster_lab_tolerance", 18))
                    m = (dE <= thr).astype(np.uint8) * 255
                    lab_union = m if lab_union is None else cv2.bitwise_or(lab_union, m)
                # Combine Lab assist with existing mask
                mask_or = cv2.bitwise_or(mask_or, lab_union) if lab_union is not None else mask_or
        except Exception:
            # Fail-safe: ignore advanced gating errors
            pass

    # Morphology with configurable iterations
    kernel = np.ones((3, 3), np.uint8)
    open_it = int(getattr(cfg, "monster_morph_open_iters", 1)) if cfg is not None else 1
    close_it = int(getattr(cfg, "monster_morph_close_iters", 1)) if cfg is not None else 1
    if open_it > 0:
        mask_or = cv2.morphologyEx(mask_or, cv2.MORPH_OPEN, kernel, iterations=open_it)
    if close_it > 0:
        mask_or = cv2.morphologyEx(mask_or, cv2.MORPH_CLOSE, kernel, iterations=close_it)

    contours, _ = cv2.findContours(mask_or, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filtered = [cnt for cnt in contours if cv2.contourArea(cnt) >= (min_area / (step * step))]
    return mask_or, filtered if filtered else None