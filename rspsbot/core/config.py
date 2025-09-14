from dataclasses import dataclass, field
from typing import Optional, Tuple, List


@dataclass
class ColorSpec:
    """Color specification with tolerance settings"""
    rgb: Tuple[int, int, int]
    tol_rgb: int = 8
    use_hsv: bool = True
    tol_h: int = 4
    tol_s: int = 30
    tol_v: int = 30


@dataclass
class ROI:
    """Region of interest on the screen"""
    left: int
    top: int
    width: int
    height: int


@dataclass
class BotConfig:
    """Main configuration for the RSPS Color Bot"""
    # Window title to focus (adjust in GUI to match your game window)
    window_title: str = "Velador - Donikk"

    # Run parameters
    scan_interval: float = 0.2
    search_step: int = 2
    # Whether to perform each detection type
    detect_tiles: bool = True
    detect_monsters: bool = True

    # Colors
    tile_color: ColorSpec = field(default_factory=lambda: ColorSpec((255, 0, 0)))

    # Multiple monster colors (OR detection)
    monster_colors: List[ColorSpec] = field(default_factory=lambda: [
        # Defaults tuned to roughly slider strength ~70
        ColorSpec((0, 255, 0), tol_rgb=35, tol_h=14, tol_s=70, tol_v=70),
        ColorSpec((255, 255, 0), tol_rgb=35, tol_h=14, tol_s=70, tol_v=70),
    ])

    extra_monster_color: ColorSpec = field(default_factory=lambda: ColorSpec((255, 255, 0)))

    # Min area for contour filtering
    tile_min_area: int = 30
    monster_min_area: int = 15

    # Click/action
    around_tile_radius: int = 120
    click_delay: float = 0.05
    click_after_found_sleep: float = 0.4
    use_precise_mode: bool = True

    # Monster detection step and fallback behavior
    monster_scan_step: int = 1  # finer scan for monsters by default
    enable_monster_full_fallback: bool = False  # optional: check whole detect bbox if none found

    # Monster detection advanced tuning
    # Morphology iterations for OR-ed monster mask
    monster_morph_open_iters: int = 1
    monster_morph_close_iters: int = 2
    # HSV gating to ignore low-saturation/low-value noise
    monster_sat_min: int = 50      # 0..255 (S channel)
    monster_val_min: int = 50      # 0..255 (V channel)
    # Optionally exclude tile-colored pixels from monster mask
    monster_exclude_tile_color: bool = True
    monster_exclude_tile_dilate: int = 1  # pixels in small/step space
    # Optional Lab-assist: add an extra mask where DeltaE (CIE76 on OpenCV Lab) is below tolerance
    monster_use_lab_assist: bool = False
    monster_lab_tolerance: int = 20  # typical 12..25 for 8-bit OpenCV Lab space

    # Search ROI (strict detection area for tiles/monsters)
    search_roi: Optional[ROI] = None

    # Overlay
    debug_overlay: bool = False
    overlay_mode: str = "tile"  # "tile", "monster", "both"
    # Debug snapshots
    debug_save_snapshots: bool = False
    debug_output_dir: str = "outputs"

    # HP bar detection (combat lock)
    hpbar_roi: Optional[ROI] = None
    hpbar_color: ColorSpec = field(default_factory=lambda: ColorSpec((255, 0, 0)))
    hpbar_min_area: int = 50
    hpbar_detect_enabled: bool = True
    hpbar_min_pixel_matches: int = 150
    hpbar_hex: str = ""

    # Humanization & Limits
    humanize_on: bool = True
    break_every_s: float = 180.0     # 0 = disabled
    break_duration_s: float = 4.0
    max_runtime_s: float = 0.0       # 0 = no limit

    # Anti-overclick
    min_monster_click_cooldown_s: float = 0.8
    min_monster_click_distance_px: int = 12

    # Post-combat delay window before searching/attacking again
    post_combat_delay_min_s: float = 1.0
    post_combat_delay_max_s: float = 3.0

    # Camera adjustments when idle / no combat
    enable_cam_adjust: bool = True
    combat_not_seen_timeout_s: float = 10.0
    cam_adjust_keys: List[str] = field(default_factory=lambda: ["up", "down", "right"])
    cam_adjust_hold_s: float = 0.08
    cam_adjust_gap_s: float = 0.03

    # Periodic micro camera nudges to vary angle
    micro_adjust_keys: List[str] = field(default_factory=lambda: ["right"])  # small nudge
    micro_adjust_hold_s: float = 0.04
    micro_adjust_gap_s: float = 0.03
    micro_adjust_every_loops: int = 8