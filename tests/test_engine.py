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


class Counters(unittest.TestCase):
    def test_counters_read(self):
        from pqgrind.ocr import Counter
        clf, ocr = Classifier(), Counter()
        for name, want in (("forge-mode.jpg", (0, 21)), ("forge-14of21.jpg", (14, 21))):
            img = cv2.imread(str(SHOTS / name))
            _, rect = clf.read(img)
            self.assertEqual(ocr.read(img, rect), want, name)
        img = cv2.imread(str(SHOTS / "research-spell-mode.jpg"))
        _, rect = clf.read(img)
        self.assertEqual(ocr.research_remaining(img, rect, clf),
                         {"G": 260, "R": 159, "Y": 82, "B": 349, "L": 28})


class Multipliers(unittest.TestCase):
    def test_multiplier_is_wild_and_multiplies(self):
        g = board({(4, 0): "G", (4, 1): "2", (5, 2): "G", (4, 2): "Z"})
        res = simulate(g, ((4, 2), (5, 2)), Research({"G": 100}).rules)
        self.assertEqual(res.gains["G"], 6)  # 3 cells x2

    def test_multiplier_does_not_match_skulls(self):
        g = board({(4, 0): "S", (4, 1): "2", (5, 2): "S", (4, 2): "Z"})
        self.assertNotIn(((4, 2), (5, 2)), valid_moves(g, Research({"G": 1}).rules))

    def test_multiplier_does_not_match_scrolls(self):
        g = board({(2, 0): "L", (2, 1): "3", (3, 2): "L", (2, 2): "Z"})
        self.assertNotIn(((2, 2), (3, 2)), valid_moves(g, Research({"L": 10}).rules))

    def test_category_completion_clears_rest(self):
        mode = Research({"R": 3})
        g = board({(0, 0): "R", (0, 1): "R", (1, 2): "R", (0, 2): "Z"})
        reds_before = sum(r.count("R") for r in g)
        res = simulate(g, ((0, 2), (1, 2)), mode.rules, None, mode.on_step)
        self.assertEqual(sum(r.count("R") for r in res.grid), 0)
        self.assertGreater(reds_before, 3)


class Screenshots1440(unittest.TestCase):
    def test_multipliers_board_and_targets(self):
        from pqgrind.ocr import Counter
        img = cv2.imread(str(SHOTS / "multipliers.jpg"))
        clf = Classifier()
        grid, rect = clf.read(img)
        want = json.loads((SHOTS / "labels.json").read_text())["multipliers.jpg"]
        self.assertEqual(["".join(r) for r in grid], want)
        self.assertEqual(Counter().research_remaining(img, rect, clf),
                         {"G": 314, "R": 212, "Y": 138, "B": 47, "L": 22})


class Shapes(unittest.TestCase):
    def test_corner_shape_counts_as_five(self):
        # Г: G G G across row 0 (c0-c2) and down column 2 (r0-r2), corner at r0c2 filled by the swap
        g = board({(0, 0): "G", (0, 1): "G", (1, 2): "G", (2, 2): "G", (0, 3): "G", (0, 2): "Z"})
        res = simulate(g, ((0, 2), (0, 3)), Research({"G": 100}).rules)
        self.assertEqual(res.scrolls_made, 2)
        self.assertEqual(res.gains["G"], 5 * 3)


class CompletedCounters(unittest.TestCase):
    def test_coloured_completed_counters_and_wide_numbers(self):
        from pqgrind.ocr import Counter
        img = cv2.imread(str(SHOTS / "green-counter bug.jpg"))
        clf = Classifier()
        _, rect = clf.read(img)
        self.assertEqual(Counter().research_remaining(img, rect, clf),
                         {"G": 163, "R": 0, "Y": 0, "B": 0, "L": 0})


class VictoryScreen(unittest.TestCase):
    def test_victory_detected_only_on_win_screens(self):
        from pqgrind.screens import Screens
        s = Screens()
        for name in ("forge-win-condition.jpg", "research-win-condition.jpg"):
            self.assertTrue(s.is_win(cv2.imread(str(SHOTS / name))), name)
        for name in ("forge-mode.jpg", "forge-14of21.jpg", "multipliers.jpg", "green-counter bug.jpg"):
            self.assertFalse(s.is_win(cv2.imread(str(SHOTS / name))), name)
