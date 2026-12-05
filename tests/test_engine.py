import json
import unittest
from pathlib import Path

import cv2

from pqgrind.board import find_runs, parse, simulate, valid_moves
from pqgrind.modes import Forge, Research
from pqgrind.vision import Classifier

SHOTS = Path(__file__).resolve().parent.parent / "screenshots"
FILL = ["BGRYPCSB", "GRYPCSBG", "RYPCSBGR", "YPCSBGRY", "PCSBGRYP", "CSBGRYPC", "SBGRYPCS", "BGRYPCSB"]


def board(overrides: dict):
    rows = [list(r) for r in FILL]
    for (r, c), v in overrides.items():
        rows[r][c] = v
    return parse(["".join(r) for r in rows])


class Engine(unittest.TestCase):
    def test_filler_has_no_runs(self):
        self.assertEqual(find_runs(parse(FILL)), [])

    def test_anvils_match_three(self):
        g = board({(0, 0): "A", (0, 1): "A", (1, 2): "A", (0, 2): "Z"})
        res = simulate(g, ((0, 2), (1, 2)), Forge.rules)
        self.assertEqual(res.anvils, 3)
        self.assertTrue(res.reset)

    def test_four_match_clears_row_with_anvil(self):
        g = board({(3, 0): "Q", (3, 1): "Q", (3, 2): "Q", (4, 3): "Q", (3, 6): "A"})
        res = simulate(g, ((3, 3), (4, 3)), Forge.rules)
        self.assertEqual(res.anvils, 1)

    def test_five_match_clears_same_gems_in_line(self):
        g = board({(0, c): "Q" for c in (0, 1, 3, 4, 7)} | {(1, 2): "Q"})
        res = simulate(g, ((0, 2), (1, 2)), Forge.rules)
        self.assertGreaterEqual(res.gains["Q"], 6)  # 5-run + the extra Q at c8

    def test_plus5_skull_explodes_neighbours(self):
        g = board({(5, 0): "S", (5, 1): "X", (6, 2): "S", (5, 2): "Z", (4, 1): "A"})
        res = simulate(g, ((5, 2), (6, 2)), Forge.rules)
        self.assertEqual(res.anvils, 1)  # anvil above the +5 skull is in the blast

    def test_research_four_makes_scroll_and_double_points(self):
        g = board({(2, 0): "Q", (2, 1): "Q", (2, 2): "Q", (3, 3): "Q", (2, 3): "Z"})
        res = simulate(g, ((2, 3), (3, 3)), Research({"Q": 100}).rules)
        self.assertEqual(res.scrolls_made, 1)
        self.assertEqual(res.gains["Q"], 8)
        self.assertEqual(res.grid[2][3], "L")

    def test_valid_moves_match_brute_force(self):
        g = parse(json.loads((SHOTS / "labels.json").read_text())["forge-mode.jpg"])
        brute = []
        for r in range(8):
            for c in range(8):
                for r2, c2 in ((r, c + 1), (r + 1, c)):
                    if r2 < 8 and c2 < 8:
                        h = [row[:] for row in g]
                        h[r][c], h[r2][c2] = h[r2][c2], h[r][c]
                        if find_runs(h):
                            brute.append(((r, c), (r2, c2)))
        self.assertEqual(sorted(valid_moves(g, Forge.rules)), sorted(brute))


class Vision(unittest.TestCase):
    def test_screenshots_read_exactly(self):
        labels = json.loads((SHOTS / "labels.json").read_text())
        clf = Classifier()
        for name, rows in labels.items():
            img = cv2.imread(str(SHOTS / name))
            for scale in (1.0, 2.0):  # 2.0 ~ 1440p
                big = cv2.resize(img, None, fx=scale, fy=scale)
                grid, _ = clf.read(big)
                self.assertEqual(["".join(r) for r in grid], rows, f"{name} x{scale}")


if __name__ == "__main__":
    unittest.main()
