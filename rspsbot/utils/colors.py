from typing import Tuple, List
import numpy as np
import cv2
from ..core.config import ColorSpec


def rgb_to_hsv_opencv(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    """Convert RGB color to HSV using OpenCV"""
    r, g, b = rgb
    swatch = np.uint8([[[b, g, r]]])  # OpenCV uses BGR input
    hsv = cv2.cvtColor(swatch, cv2.COLOR_BGR2HSV)[0, 0]
    return int(hsv[0]), int(hsv[1]), int(hsv[2])


def build_mask(img_bgr, spec: ColorSpec, step: int, precise: bool, min_area: int):
    """Build a binary mask for a single color spec and return (mask, contours)."""
    h, w = img_bgr.shape[:2]
    small = img_bgr[0:h:step, 0:w:step] if step > 1 else img_bgr

    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h0, s0, v0 = rgb_to_hsv_opencv(spec.rgb)
    low_h = (h0 - spec.tol_h) % 180
    high_h = (h0 + spec.tol_h) % 180

    if low_h <= high_h:
        lower = np.array([low_h, max(0, s0 - spec.tol_s), max(0, v0 - spec.tol_v)], dtype=np.uint8)
        upper = np.array([high_h, min(255, s0 + spec.tol_s), min(255, v0 + spec.tol_v)], dtype=np.uint8)
        mask_hsv = cv2.inRange(hsv, lower, upper)
    else:
        lower1 = np.array([0, max(0, s0 - spec.tol_s), max(0, v0 - spec.tol_v)], dtype=np.uint8)
        upper1 = np.array([high_h, min(255, s0 + spec.tol_s), min(255, v0 + spec.tol_v)], dtype=np.uint8)
        lower2 = np.array([low_h, max(0, s0 - spec.tol_s), max(0, v0 - spec.tol_v)], dtype=np.uint8)
        upper2 = np.array([179, min(255, s0 + spec.tol_s), min(255, v0 + spec.tol_v)], dtype=np.uint8)
        mask_hsv = cv2.inRange(hsv, lower1, upper1) | cv2.inRange(hsv, lower2, upper2)

    b0, g0, r0 = spec.rgb[2], spec.rgb[1], spec.rgb[0]
    lower_rgb = np.array([max(0, b0 - spec.tol_rgb), max(0, g0 - spec.tol_rgb), max(0, r0 - spec.tol_rgb)], dtype=np.uint8)
    upper_rgb = np.array([min(255, b0 + spec.tol_rgb), min(255, g0 + spec.tol_rgb), min(255, r0 + spec.tol_rgb)], dtype=np.uint8)
    mask_rgb = cv2.inRange(small, lower_rgb, upper_rgb)

    mask = cv2.bitwise_and(mask_hsv, mask_rgb) if spec.use_hsv and precise else (mask_hsv if spec.use_hsv else mask_rgb)

    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=1)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filtered = [cnt for cnt in contours if cv2.contourArea(cnt) >= (min_area / (step * step))]
    return mask, filtered if filtered else None