"""CLI: python -m pqgrind {analyze,calibrate,run,report}"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from .board import fmt, valid_moves
from .modes import Forge, Research, parse_targets
from .screens import Screens
from .solver import rank
from .stats import Stats
from .ocr import FORGE_COUNTER, RESEARCH_COUNTERS, Counter, build_templates
from .vision import Classifier, build_prototypes, cell_center, locate_board

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "screenshots"


def make_mode(args, remaining: dict | None = None):
    if args.mode == "forge":
        return Forge(args.anvils)
    if args.targets:
        return Research(parse_targets(args.targets))
    if remaining:
        return Research(remaining)
    sys.exit("could not read research targets from screen; pass --targets G=260,R=159,Y=82,B=349,L=28")


def cmd_analyze(args):
    img = cv2.imread(args.image)
    if img is None:
        sys.exit(f"cannot read {args.image}")
    clf, ocr = Classifier(), Counter()
    grid, rect = clf.read(img)
    if grid is None:
        sys.exit("board not found")
    print(f"board rect: {rect}\n{fmt(grid)}\n")
    remaining = None
    if args.mode == "forge":
        print(f"anvil counter: {ocr.read(img, rect)}")
    else:
        remaining = ocr.research_remaining(img, rect, clf)
        print(f"research remaining: {remaining}")
    mode = make_mode(args, remaining)
    t = time.time()
    ranked = rank(grid, mode)
    print(f"{len(ranked)} valid moves, ranked in {time.time() - t:.2f}s")
    for ch in ranked[:args.top]:
        (r1, c1), (r2, c2) = ch.move
        print(f"  r{r1 + 1}c{c1 + 1} <-> r{r2 + 1}c{c2 + 1}  score={ch.score:8.1f}  {ch.expected}")


def cmd_calibrate(args):
    labels = json.loads((SHOTS / "labels.json").read_text())
    n = build_prototypes([(SHOTS / f, rows) for f, rows in labels.items()])
    print(f"saved {n} gem prototypes")
    samples = []
    for f, texts in json.loads((SHOTS / "counters.json").read_text()).items():
        img = cv2.imread(str(SHOTS / f))
        boxes = [FORGE_COUNTER] if f.startswith("forge") else RESEARCH_COUNTERS
        samples += [(img, locate_board(img), b, t) for b, t in zip(boxes, texts)]
    print(f"saved {build_templates(samples)} digit templates")


def cmd_report(args):
    print(Stats(args.db).report(args.mode_filter))


# ---------------------------------------------------------------- live bot (Windows)

def cmd_run(args):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # real pixels for capture and clicks
    import mss
    import pyautogui
    pyautogui.FAILSAFE = True  # slam the mouse into a screen corner to abort
    pyautogui.PAUSE = 0.05

    clf, ocr, screens = Classifier(), Counter(), Screens()
    last_img = [None]
    stats = Stats(args.db)
    sct = (getattr(mss, "MSS", None) or mss.mss)()  # mss>=10 renamed mss.mss -> mss.MSS
    mon = sct.monitors[args.monitor]

    last_status = [None]

    def status(msg, img=None):
        if msg != last_status[0]:  # print each new state once, not every poll
            print(msg)
            if img is not None:
                path = ROOT / "debug-capture.jpg"
                cv2.imwrite(str(path), img)
                print(f"  saved what the bot sees to {path}")
            last_status[0] = msg

    def grab():
        img = np.ascontiguousarray(np.asarray(sct.grab(mon))[:, :, :3])
        last_img[0] = img
        grid, rect = clf.read(img)
        if grid is None:
            dark = " (capture is black: use windowed or borderless mode)" if img.mean() < 5 else ""
            status(f"waiting: board not found on monitor {args.monitor} "
                   f"{mon['width']}x{mon['height']}{dark}", img)
        elif any("?" in row for row in grid):
            status("waiting: some cells not recognised:\n" + fmt(grid), img)
        else:
            status("board found")
        return grid, rect, img

    def stable_board(timeout=8.0):
        """Wait until two reads in a row agree and every cell is recognised."""
        prev, t0 = None, time.time()
        while time.time() - t0 < timeout:
            grid, rect, img = grab()
            if grid is not None and prev is not None and grid == prev \
                    and not any("?" in row for row in grid):
                return grid, rect, img
            prev = grid
            time.sleep(args.poll)
        return None, None, None

    print(f"mode={args.mode} click={'ON' if args.click else 'OFF (dry run)'}  Ctrl+C to stop")
    attempt, n_moves, anvils, mode, prev_grid = None, 0, 0, None, None
    try:
        while True:
            grid, rect, img = stable_board()
            if grid is None and last_img[0] is not None and screens.is_win(last_img[0]):
                print("victory screen detected -> win")
                if attempt is not None:
                    stats.end(attempt, "win")
                return
            if grid is None:
                if attempt is not None:
                    won = args.mode == "forge" and anvils >= mode.target
                    print(f"board gone -> attempt ended ({'win' if won else 'unknown result'})")
                    stats.end(attempt, "win" if won else "ended")
                    attempt, prev_grid = None, None
                time.sleep(1)
                continue
            remaining = ocr.research_remaining(img, rect, clf) if args.mode == "research" else None
            if attempt is None and args.click:
                attempt, n_moves, anvils = stats.start(args.mode), 0, 0
                mode, prev_grid = make_mode(args, remaining), None
                print(f"attempt #{attempt} started")
            mode = mode or make_mode(args, remaining)

            if args.mode == "forge":
                counter = ocr.read(img, rect)  # on-screen "X / 21" is the source of truth
                if counter:
                    now_total, mode.target = counter
                    got = now_total - anvils if attempt is not None and prev_grid is not None else 0
                    anvils = now_total
                else:  # fallback: infer from the board
                    got = 0
                    if prev_grid is not None:
                        was = sum(r.count("A") + r.count("H") for r in prev_grid)
                        now = sum(r.count("A") + r.count("H") for r in grid)
                        changed = sum(a != b for ra, rb in zip(prev_grid, grid) for a, b in zip(ra, rb))
                        got = was if (was and changed > 40) else max(0, was - now)  # >40 = reset
                        anvils += got
                if got > 0 and attempt is not None:
                    stats.set_anvils(attempt, n_moves, got, anvils)
                    print(f"  anvil! total {anvils}/{mode.target}")
                if anvils >= mode.target:
                    if attempt is not None:
                        stats.end(attempt, "win")
                    print("forge target reached")
                    return
            elif remaining is not None:
                mode.remaining = {k: v for k, v in remaining.items() if v > 0}
                if mode.done:
                    if attempt is not None:
                        stats.end(attempt, "win")
                    print("research targets reached")
                    return

            if not valid_moves(grid, mode.rules):
                print("no valid moves -> defeat")
                if attempt is not None:
                    stats.end(attempt, "loss")
                attempt, prev_grid = None, None
                time.sleep(3)
                continue

            best = rank(grid, mode, samples=args.samples)[0]
            (r1, c1), (r2, c2) = best.move
            print(f"move {n_moves + 1}: r{r1 + 1}c{c1 + 1} <-> r{r2 + 1}c{c2 + 1} "
                  f"score={best.score:.1f} {best.expected}")
            if not args.click:
                time.sleep(2)
                continue
            for r, c in best.move:
                x, y = cell_center(rect, r, c)
                pyautogui.click(mon["left"] + x, mon["top"] + y)
                time.sleep(0.15)
            # park the cursor left of the board: the hover glow would confuse recognition
            pyautogui.moveTo(mon["left"] + max(0, rect[0] - rect[2] // 10), mon["top"] + rect[1] + rect[3] // 2)
            n_moves += 1
            stats.move(attempt, n_moves, best.move, best.score, 0, "/".join("".join(r) for r in grid))
            if isinstance(mode, Research) and remaining is None:  # counters unreadable: estimate
                mode.apply(best.expected["gains"])
            prev_grid = grid
            time.sleep(args.settle)
    except KeyboardInterrupt:
        if attempt is not None:
            stats.end(attempt, "stopped")
        print("\nstopped")


def main():
    p = argparse.ArgumentParser(prog="pqgrind")
    sub = p.add_subparsers(dest="cmd", required=True)

    def mode_args(sp):
        sp.add_argument("--mode", choices=["forge", "research"], required=True)
        sp.add_argument("--anvils", type=int, default=21, help="forge anvil target")
        sp.add_argument("--targets", help="research remaining points (default: read from screen), e.g. G=260,R=159,Y=82,B=349,L=28")

    a = sub.add_parser("analyze", help="read a screenshot and rank moves")
    a.add_argument("image")
    a.add_argument("--top", type=int, default=5)
    mode_args(a)
    a.set_defaults(fn=cmd_analyze)

    sub.add_parser("calibrate", help="rebuild gem prototypes from screenshots/labels.json") \
        .set_defaults(fn=cmd_calibrate)

    r = sub.add_parser("run", help="play live (dry run unless --click)")
    mode_args(r)
    r.add_argument("--click", action="store_true", help="actually click (otherwise only print moves)")
    r.add_argument("--monitor", type=int, default=1)
    r.add_argument("--samples", type=int, default=12)
    r.add_argument("--poll", type=float, default=0.25)
    r.add_argument("--settle", type=float, default=1.0, help="seconds to wait after a move")
    r.add_argument("--db", default=str(ROOT / "stats.sqlite"))
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("report", help="print stats")
    s.add_argument("--mode", dest="mode_filter", choices=["forge", "research"])
    s.add_argument("--db", default=str(ROOT / "stats.sqlite"))
    s.set_defaults(fn=cmd_report)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
