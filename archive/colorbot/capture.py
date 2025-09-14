from typing import Optional, Dict, List
import time
import numpy as np
import mss

class Capture:
    def __init__(self):
        self._window_bbox: Optional[Dict] = None

    def list_windows(self) -> List[str]:
        # On Linux, pygetwindow is not supported
        # We'll return an empty list for now
        return []

    def focus_window(self, title_substr: str, retries: int = 5, sleep_s: float = 0.3, exact: bool = False) -> bool:
        # On Linux, pygetwindow is not supported
        # We'll always return False to indicate focus is not possible
        return False

    def get_window_bbox(self) -> Dict:
        # fallback naar primair scherm als niet gefocust
        with mss.mss() as sct:
            if self._window_bbox is not None:
                return self._window_bbox
            mon = sct.monitors[1]
            return {"left": mon["left"], "top": mon["top"], "width": mon["width"], "height": mon["height"]}

    def capture(self, bbox: Dict):
        # MSS per call (threadsafe)
        with mss.mss() as sct:
            img = sct.grab(bbox)
        return np.array(img)[:, :, :3]  # BGR