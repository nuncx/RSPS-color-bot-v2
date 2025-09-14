from dataclasses import dataclass, field
from typing import Optional, Tuple, List


@dataclass
class ColorSpec:
    rgb: Tuple[int, int, int]
    tol_rgb: int = 8
    use_hsv: bool = True
    tol_h: int = 4
    tol_s: int = 30
    tol_v: int = 30


@dataclass
class ROI:
    left: int
    top: int
    width: int
    height: int


@dataclass
class BotConfig:
    # Titel van het te focussen gamevenster (pas aan in de GUI naar "Velador - Donikk")
    window_title: str = "Velador - Donikk"

    # Run parameters
    scan_interval: float = 0.2
    search_step: int = 2

    # Kleuren
    tile_color: ColorSpec = field(default_factory=lambda: ColorSpec((255, 0, 0)))

    # Meerdere monsterkleuren (OR-detectie)
    monster_colors: List[ColorSpec] = field(default_factory=lambda: [
        ColorSpec((0, 255, 0)),       # voorbeeld-kleur 1
        ColorSpec((255, 255, 0)),     # voorbeeld-kleur 2
    ])

    extra_monster_color: ColorSpec = field(default_factory=lambda: ColorSpec((255, 255, 0)))

    # Min area voor contour filtering
    tile_min_area: int = 30
    monster_min_area: int = 20

    # Klik/actie
    around_tile_radius: int = 80
    click_delay: float = 0.05
    click_after_found_sleep: float = 0.4
    use_precise_mode: bool = True

    # Algemene ROI (optioneel)
    use_roi_only: bool = False
    roi: Optional[ROI] = None

    # Zoek-ROI (strikt detectiegebied voor tiles/monsters)
    search_roi: Optional[ROI] = None
    use_search_roi_only: bool = False

    # Overlay
    debug_overlay: bool = False
    overlay_mode: str = "tile"  # "tile", "monster", "both"

    # HP-bar detectie (combat lock)
    hpbar_roi: Optional[ROI] = None
    hpbar_color: ColorSpec = field(default_factory=lambda: ColorSpec((255, 0, 0)))
    hpbar_min_area: int = 50
    hpbar_detect_enabled: bool = True
    hpbar_min_pixel_matches: int = 150
    hpbar_hex: str = ""

    # Humanization & Limits
    humanize_on: bool = True
    break_every_s: float = 180.0     # 0 = uit
    break_duration_s: float = 4.0
    max_runtime_s: float = 0.0       # 0 = geen limiet

    # Anti-overclick
    min_monster_click_cooldown_s: float = 0.8
    min_monster_click_distance_px: int = 12
