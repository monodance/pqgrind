"""Read "X / Y" counters next to the board with tiny digit templates (no Tesseract needed)."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

TPL_PATH = Path(__file__).with_name("data") / "digits.json"
TW, TH = 12, 20

# Counter boxes relative to the board rect (x, y, w, h): fractions of board width/height,
# x measured from the board's right edge.
FORGE_COUNTER = (0.20, 0.45, 0.415, 0.465)
RESEARCH_COUNTERS = [(0.27, 0.48, yc - 0.025, yc + 0.025) for yc in (0.396, 0.526, 0.657, 0.787, 0.918)]


def crop(img, rect, box):
    x, y, w, h = rect
    x0, x1, y0, y1 = box
    return img[int(y + y0 * h):int(y + y1 * h), int(x + w + x0 * w):int(x + w + x1 * w)]


def glyphs(region) -> list[np.ndarray]:
    """Binary glyph images, left to right."""
    if region.size == 0:
        return []
    gray = region.max(axis=2)  # brightest channel: completed counters turn red/yellow/blue
    _, m = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    boxes = sorted((tuple(int(v) for v in st[i][:4]) for i in range(1, n)
                    if st[i][3] > 0.35 * region.shape[0]), key=lambda b: b[0])
    out = []
    for bx, by, bw, bh in boxes:
        g = m[by:by + bh, bx:bx + bw]
        out.append((cv2.resize(g, (TW, TH), interpolation=cv2.INTER_AREA) > 127).astype(np.uint8))
    return out


class Counter:
    def __init__(self, path: Path = TPL_PATH, max_err: float = 0.25):
        data = json.loads(path.read_text())
        self.chars = [d["c"] for d in data]
        self.tpls = np.array([d["t"] for d in data], np.uint8).reshape(-1, TH, TW)
        self.max_err = max_err

    def read_text(self, region) -> str | None:
        s = ""
        for g in glyphs(region):
            err = np.abs(self.tpls.astype(int) - g).mean(axis=(1, 2))
            i = int(err.argmin())
            if err[i] > self.max_err:
                return None
            s += self.chars[i]
        return s

    def read(self, img, rect, box=FORGE_COUNTER) -> tuple[int, int] | None:
        text = self.read_text(crop(img, rect, box))
        if not text or text.count("/") != 1:
            return None
        a, b = text.split("/")
        return (int(a), int(b)) if a.isdigit() and b.isdigit() else None

    def research_remaining(self, img, rect, clf) -> dict[str, int] | None:
        """Points still needed per research category, keyed by the icon next to each counter."""
        out = {}
        for box in RESEARCH_COUNTERS:
            val = self.read(img, rect, box)
            yc = (box[2] + box[3]) / 2
            icon = crop(img, rect, (0.15, 0.25, yc - 0.055, yc + 0.055))
            if icon.size == 0 or icon.max(axis=2).mean() < 40:
                continue  # no target in this row (spell with fewer targets)
            if val is None:
                return None  # a target is there but unreadable: don't guess
            key = clf.nearest_of(icon, "BGRYL")
            if key in out:
                return None
            out[key] = max(0, val[1] - val[0])
        return out or None


def build_templates(samples, out: Path = TPL_PATH) -> int:
    """samples: (image, board rect, box, expected text like '14/21')."""
    data = []
    for img, rect, box, text in samples:
        gs = glyphs(crop(img, rect, box))
        if len(gs) != len(text):
            raise ValueError(f"expected {text!r}, segmented {len(gs)} glyphs")
        data += [{"c": ch, "t": g.flatten().tolist()} for ch, g in zip(text, gs)]
    # no '9' on any screenshot yet: use a rotated '6' (same font) until a real one is added
    if not any(d["c"] == "9" for d in data):
        six = next((d for d in data if d["c"] == "6"), None)
        if six:
            t = np.array(six["t"], np.uint8).reshape(TH, TW)[::-1, ::-1]
            data.append({"c": "9", "t": t.flatten().tolist()})
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(data))
    return len(data)
