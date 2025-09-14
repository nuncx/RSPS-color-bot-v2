from typing import Optional, Dict, List
import time
import numpy as np
import mss
import threading

class Capture:
    """Screen capture utility for the bot"""
    
    def __init__(self):
        self._window_bbox: Optional[Dict] = None
        # Use a per-thread MSS instance; MSS is not thread-safe across threads
        self._tls = threading.local()

    def _get_mss(self):
        """Get or create an MSS instance bound to the current thread."""
        inst = getattr(self._tls, 'mss', None)
        if inst is None:
            inst = mss.mss()
            self._tls.mss = inst
        return inst

    def list_windows(self) -> List[str]:
        """List available window titles (platform dependent)"""
        try:
            import pygetwindow as gw
            return [w.title for w in gw.getAllWindows() if w.title]
        except ImportError:
            return []

    def focus_window(self, title_substr: str, retries: int = 5, sleep_s: float = 0.3, exact: bool = False) -> bool:
        """Try to focus a window by title (platform dependent)"""
        try:
            import pygetwindow as gw
            ok = False
            for _ in range(retries):
                wins = gw.getAllWindows()
                if exact:
                    candidates = [w for w in wins if w.title == title_substr]
                else:
                    candidates = [w for w in wins if title_substr.lower() in w.title.lower()]
                candidates.sort(key=lambda w: (w.isMinimized, -w.width * w.height))
                for w in candidates:
                    try:
                        if w.isMinimized:
                            w.restore()
                            time.sleep(sleep_s)
                        w.activate()
                        time.sleep(sleep_s)
                        self._window_bbox = {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
                        ok = True
                        break
                    except Exception:
                        continue
                if ok:
                    break
                time.sleep(sleep_s)
            return ok
        except ImportError:
            # pygetwindow not available (e.g., on Linux)
            return False

    def get_window_bbox(self) -> Dict:
        """Get the bounding box of the focused window or primary screen"""
        # Fallback to primary screen if not focused
        if self._window_bbox is not None:
            return self._window_bbox
        mon = self._get_mss().monitors[1]  # Primary monitor
        return {"left": mon["left"], "top": mon["top"], "width": mon["width"], "height": mon["height"]}

    def capture(self, bbox: Dict):
        """Capture a region of the screen"""
        img = self._get_mss().grab(bbox)
        return np.array(img)[:, :, :3]  # BGR format
        
    def __del__(self):
        """Clean up resources"""
        try:
            inst = getattr(self._tls, 'mss', None)
            if inst:
                inst.close()
        except Exception:
            pass