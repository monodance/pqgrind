"""Board location and gem recognition from a screenshot (resolution independent)."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from .board import N, UNKNOWN, Grid

PROTO_PATH = Path(__file__).with_name("data") / "prototypes.json"
HUE_BINS = 12


def locate_board(img: np.ndarray) -> tuple[int, int, int, int] | None:
    """Return inner (x, y, w, h) of the white-framed board, or None if not visible.

    The frame is the only large square made of long, straight, light-grey lines, so we keep
    only long horizontal/vertical strokes (gems can't produce those) and look for a square.
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 2] > 170) & (hsv[..., 1] < 60)).astype(np.uint8) * 255
    h_img, w_img = mask.shape
    k = max(20, int(0.2 * min(h_img, w_img)))
    lines = cv2.bitwise_or(
        cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1))),
        cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, k))))
    lines = cv2.dilate(lines, np.ones((5, 5), np.uint8))  # close small gaps at the corners
    contours, _ = cv2.findContours(lines, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w < 0.25 * min(h_img, w_img) or not 0.9 < w / h < 1.1:
            continue
        sides = [lines[y + 2, x:x + w], lines[y + h - 3, x:x + w], lines[y:y + h, x + 2], lines[y:y + h, x + w - 3]]
        if min(sd.mean() for sd in sides) < 0.7 * 255:  # all four sides must be there
            continue
        if best is None or w * h > best[2] * best[3]:
            best = (x, y, w, h)
    if best is None:
        return None
    x, y, w, h = best
    t = max(4, round(w / 120))  # frame thickness + dilation
    return x + t, y + t, w - 2 * t, h - 2 * t


def cell_features(patch_bgr: np.ndarray) -> np.ndarray:
    patch = cv2.resize(patch_bgr, (40, 40), interpolation=cv2.INTER_AREA)[8:32, 8:32]
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float32)
    sat = hsv[hsv[:, 1] > 90]
    sat_frac = len(sat) / len(hsv)
    hist = np.zeros(HUE_BINS, np.float32)
    if len(sat):
        hist = np.histogram(sat[:, 0], bins=HUE_BINS, range=(0, 180))[0].astype(np.float32)
        hist = hist / hist.sum() * sat_frac
    white = ((hsv[:, 1] < 50) & (hsv[:, 2] > 170)).mean()
    v = hsv[:, 2].mean() / 255
    return np.concatenate([hist * 2, [sat_frac, v, white * 2]]).astype(np.float32)


def center_patch(patch_bgr: np.ndarray) -> np.ndarray:
    """Grayscale centre of a cell, used to tell multiplier values (x3 vs x5) apart."""
    g = cv2.cvtColor(cv2.resize(patch_bgr, (40, 40), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return g[10:30, 10:30].astype(np.float32).flatten() / 255


def cells(img: np.ndarray, rect) -> list[list[np.ndarray]]:
    x, y, w, h = rect
    cw, ch = w / N, h / N
    return [[img[int(y + r * ch):int(y + (r + 1) * ch), int(x + c * cw):int(x + (c + 1) * cw)]
             for c in range(N)] for r in range(N)]


def cell_center(rect, r: int, c: int) -> tuple[int, int]:
    x, y, w, h = rect
    return int(x + (c + 0.5) * w / N), int(y + (r + 0.5) * h / N)


class Classifier:
    def __init__(self, path: Path = PROTO_PATH, max_dist: float = 0.35):
        data = json.loads(path.read_text())
        self.labels = [d["label"] for d in data]
        self.feats = np.array([d["f"] for d in data], np.float32)
        self.max_dist = max_dist
        self.digit_labels = [d["label"] for d in data if "p" in d]
        self.digit_patches = np.array([d["p"] for d in data if "p" in d], np.float32)

    def classify(self, patch) -> tuple[str, float]:
        f = cell_features(patch)
        d = np.linalg.norm(self.feats - f, axis=1)
        i = int(d.argmin())
        if d[i] <= self.max_dist:
            label = self.labels[i]
            if label.isdigit() and len(self.digit_patches):  # multiplier: pick value by its digit
                pd = np.abs(self.digit_patches - center_patch(patch)).mean(axis=1)
                label = self.digit_labels[int(pd.argmin())]
            return label, float(d[i])
        # purple star (XP) fallback: mostly saturated pixels with hue ~135-165
        if f[HUE_BINS] > 0.5 and f[9:11].sum() / 2 > 0.6 * f[HUE_BINS]:
            return "P", float(d[i])
        return UNKNOWN, float(d[i])

    def nearest_of(self, patch, allowed: str) -> str:
        """Closest label among `allowed`, no distance cut-off (e.g. target icons)."""
        f = cell_features(patch)
        idx = [i for i, l in enumerate(self.labels) if l in allowed]
        d = np.linalg.norm(self.feats[idx] - f, axis=1)
        return self.labels[idx[int(d.argmin())]]

    def read(self, img) -> tuple[Grid | None, tuple | None]:
        rect = locate_board(img)
        if rect is None:
            return None, None
        grid = [[self.classify(p)[0] for p in row] for row in cells(img, rect)]
        return grid, rect


def build_prototypes(samples: list[tuple[str, list[str]]], out: Path = PROTO_PATH):
    """samples: (image path, 8 label rows). Writes one feature vector per labelled cell."""
    data = []
    for path, rows in samples:
        img = cv2.imread(str(path))
        if img is None:
            raise FileNotFoundError(path)
        rect = locate_board(img)
        if rect is None:
            raise ValueError(f"board not found in {path}")
        for r, row in enumerate(cells(img, rect)):
            for c, patch in enumerate(row):
                item = {"label": rows[r][c], "f": cell_features(patch).round(4).tolist()}
                if rows[r][c].isdigit():
                    item["p"] = center_patch(patch).round(3).tolist()
                data.append(item)
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(data))
    return len(data)
