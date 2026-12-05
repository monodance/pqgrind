"""Detect non-board screens (victory modal) by template matching, scale independent."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

WIN_TPL = Path(__file__).with_name("data") / "win_emblem.png"
WORK_W = 640  # screenshots are downscaled to this width before matching


class Screens:
    def __init__(self, threshold: float = 0.6):
        self.tpl = cv2.imread(str(WIN_TPL))
        self.threshold = threshold

    def win_score(self, img: np.ndarray) -> float:
        """Best match of the victory emblem (winged sword, left of 'Победа!')."""
        f = WORK_W / img.shape[1]
        small = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        best = 0.0
        # template was cut from a 2558 px wide window at 0.2 -> 0.25 of work scale
        base = WORK_W / 2558 / 0.2
        for s in np.linspace(0.6, 1.4, 9):
            t = cv2.resize(self.tpl, None, fx=base * s, fy=base * s, interpolation=cv2.INTER_AREA)
            if t.shape[0] >= small.shape[0] or t.shape[1] >= small.shape[1] or min(t.shape[:2]) < 10:
                continue
            best = max(best, float(cv2.matchTemplate(small, t, cv2.TM_CCOEFF_NORMED).max()))
        return best

    def is_win(self, img: np.ndarray) -> bool:
        return self.win_score(img) >= self.threshold
