"""Shared 8x8 board engine: swaps, matches, specials, gravity and cascades.

Cell codes:
  B G R Y  blue/green/red/yellow mana
  P        purple star
  C        coin
  S        skull
  X        +5 skull (matches with S, explodes its 3x3 neighbourhood when cleared)
  A        anvil (forge; matches 3/4/5 like a gem, also destroyed by line clears/explosions)
  H        hammer (forge, not seen on a screenshot yet; treated like an anvil)
  L        scroll (research)
  2-5      research multiplier xN: wildcard for mana colours (not scrolls), multiplies the run's points
  ?        unknown (not yet refilled / not recognised)
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

N = 8
UNKNOWN = "?"
BASIC = "BGRYPCS"  # what the game drops in as refill (approximation)
WILD_FOR = "BGRY"  # what a multiplier can stand in for (mana colours only, not scrolls)


def is_wild(cell: str) -> bool:
    return cell.isdigit()


def match_key(cell: str) -> str | None:
    if cell == "X":
        return "S"
    if cell == UNKNOWN or is_wild(cell):
        return None
    return cell  # anvils/hammers match 3/4/5 like gems


Grid = list[list[str]]
Move = tuple[tuple[int, int], tuple[int, int]]


def parse(rows: list[str]) -> Grid:
    assert len(rows) == N and all(len(r) == N for r in rows), rows
    return [list(r) for r in rows]


def fmt(grid: Grid) -> str:
    return "\n".join(" ".join(r) for r in grid)


@dataclass
class Run:
    key: str
    cells: list[tuple[int, int]]
    horizontal: bool
    wild_mult: int = 1  # product of multipliers inside the run


def find_runs(g: Grid) -> list[Run]:
    runs: list[Run] = []
    for horizontal in (True, False):
        for a in range(N):
            line = [g[a][i] if horizontal else g[i][a] for i in range(N)]
            keys = {match_key(c) for c in line} - {None}
            for key in keys:
                wild_ok = key in WILD_FOR
                ok = [match_key(c) == key or (wild_ok and is_wild(c)) for c in line]
                b = 0
                while b < N:
                    if not ok[b]:
                        b += 1
                        continue
                    e = b
                    while e < N and ok[e]:
                        e += 1
                    seg = range(b, e)
                    if e - b >= 3 and any(match_key(line[i]) == key for i in seg):
                        mult = 1
                        for i in seg:
                            if is_wild(line[i]):
                                mult *= int(line[i])
                        cells = [(a, i) if horizontal else (i, a) for i in seg]
                        runs.append(Run(key, cells, horizontal, mult))
                    b = e
    return runs


@dataclass
class Rules:
    """Mode-specific rule switches used by the simulator."""
    line_clear_on_4: bool = False      # forge: 4-match clears its row/column
    same_clear_on_5: bool = False      # forge: 5-match clears same gems in its row/column
    scrolls_on_4_5: bool = False       # research: 4 -> 1 scroll, 5 -> 2 scrolls, x2/x3 points
    heroic_runs: int = 5               # runs in one move needed for Heroic Effort
    heroic_clears: str = ""            # research: clear these cells on Heroic Effort
    reset_on_anvil: bool = False       # forge: destroying an anvil resets the board
    anvil_swappable: bool = True


@dataclass
class Result:
    gains: dict[str, int] = field(default_factory=dict)  # points per match key (research)
    cleared: int = 0
    runs: int = 0
    anvils: int = 0
    scrolls_made: int = 0
    heroic: bool = False
    reset: bool = False
    grid: Grid | None = None


def swappable(cell: str, rules: Rules) -> bool:
    if cell == UNKNOWN:
        return False
    if cell in "AH":
        return rules.anvil_swappable
    return True


def all_swaps(g: Grid, rules: Rules):
    for r in range(N):
        for c in range(N):
            for dr, dc in ((0, 1), (1, 0)):
                r2, c2 = r + dr, c + dc
                if r2 < N and c2 < N and swappable(g[r][c], rules) and swappable(g[r2][c2], rules):
                    yield (r, c), (r2, c2)


def _creates_match(g: Grid, r: int, c: int) -> bool:
    """Fast local check, valid only when the board has no multipliers."""
    key = match_key(g[r][c])
    if key is None:
        return False
    for dr, dc in ((0, 1), (1, 0)):
        n = 1
        for s in (1, -1):
            rr, cc = r + dr * s, c + dc * s
            while 0 <= rr < N and 0 <= cc < N and match_key(g[rr][cc]) == key:
                n += 1
                rr += dr * s
                cc += dc * s
        if n >= 3:
            return True
    return False


def valid_moves(g: Grid, rules: Rules) -> list[Move]:
    out = []
    wild = any(is_wild(c) for row in g for c in row)
    for (a, b) in all_swaps(g, rules):
        _swap(g, a, b)
        if wild:
            hit = any(a in run.cells or b in run.cells for run in find_runs(g))
        else:
            hit = _creates_match(g, *a) or _creates_match(g, *b)
        if hit:
            out.append((a, b))
        _swap(g, a, b)
    return out


def _swap(g: Grid, a, b):
    g[a[0]][a[1]], g[b[0]][b[1]] = g[b[0]][b[1]], g[a[0]][a[1]]


def _group(runs: list[Run], g: Grid) -> list[dict]:
    """Merge same-colour runs that cross or touch (L/T/Г shapes) into one match.

    A Г made of 3 + 3 sharing the corner is 5 gems, so it counts as a 5-match.
    """
    groups: list[dict] = []
    for run in runs:
        cells = set(run.cells)
        hit = [gr for gr in groups if gr["key"] == run.key and gr["cells"] & cells]
        merged = {"key": run.key, "cells": cells, "runs": [run]}
        for gr in hit:
            merged["cells"] |= gr["cells"]
            merged["runs"] += gr["runs"]
            groups.remove(gr)
        groups.append(merged)
    for gr in groups:
        mult = 1
        for r, c in gr["cells"]:
            if is_wild(g[r][c]):
                mult *= int(g[r][c])
        gr["wild_mult"] = mult
        gr["cells"] = sorted(gr["cells"])
    return groups


def simulate(grid: Grid, move: Move, rules: Rules, rng: random.Random | None = None,
             on_step=None) -> Result:
    """Apply a move and resolve all cascades.

    rng=None refills with UNKNOWN (deterministic part only); otherwise random BASIC gems.
    on_step(result, grid) may return extra cells to clear (e.g. research category completion).
    """
    g = [row[:] for row in grid]
    _swap(g, *move)
    res = Result()
    focus = {move[0], move[1]}
    first = True
    while True:
        runs = find_runs(g)
        extra = on_step(res, g) if (on_step and not first) else set()
        if not runs and not extra:
            break
        res.runs += len(runs)
        clear: set[tuple[int, int]] = set(extra)
        spawn: dict[tuple[int, int], str] = {}
        counted: set[tuple[int, int]] = set()
        for grp in _group(runs, g):
            cells = grp["cells"]
            n = len(cells)
            mult = 1
            clear.update(cells)
            if rules.scrolls_on_4_5 and n >= 4:
                mult = 2 if n == 4 else 3
                k = 1 if n == 4 else 2
                spots = [p for p in cells if p in focus] + [p for p in cells if p not in focus]
                for p in spots[:k]:
                    spawn[p] = "L"
                res.scrolls_made += k
            for run in grp["runs"]:
                line = [(run.cells[0][0], i) if run.horizontal else (i, run.cells[0][1]) for i in range(N)]
                if rules.line_clear_on_4 and n == 4:
                    clear.update(line)
                if rules.same_clear_on_5 and n >= 5:
                    clear.update(p for p in line if match_key(g[p[0]][p[1]]) == grp["key"])
            res.gains[grp["key"]] = res.gains.get(grp["key"], 0) + n * mult * grp["wild_mult"]
            counted.update(cells)
        # +5 skull explosions (chain)
        todo = [p for p in clear if g[p[0]][p[1]] == "X"]
        exploded = set()
        while todo:
            r, c = todo.pop()
            if (r, c) in exploded:
                continue
            exploded.add((r, c))
            for rr in range(max(0, r - 1), min(N, r + 2)):
                for cc in range(max(0, c - 1), min(N, c + 2)):
                    if (rr, cc) not in clear:
                        clear.add((rr, cc))
                        if g[rr][cc] == "X":
                            todo.append((rr, cc))
        for p in clear:
            cell = g[p[0]][p[1]]
            if cell in "AH":
                res.anvils += 1
            elif p not in counted:
                k = match_key(cell)
                if k:
                    res.gains[k] = res.gains.get(k, 0) + 1
        res.cleared += len(clear)
        if rules.reset_on_anvil and res.anvils:
            res.reset = True
            res.grid = None
            return res
        for p, v in spawn.items():
            clear.discard(p)
            g[p[0]][p[1]] = v
        _gravity(g, clear, rng)
        first = False
        focus = set()
    if rules.heroic_runs and res.runs >= rules.heroic_runs:
        res.heroic = True
        if rules.heroic_clears:
            hc = {(r, c) for r in range(N) for c in range(N) if g[r][c] in rules.heroic_clears}
            res.cleared += len(hc)
            _gravity(g, hc, rng)
    res.grid = g
    return res


def _gravity(g: Grid, clear: set, rng):
    for c in range(N):
        col = [g[r][c] for r in range(N) if (r, c) not in clear]
        missing = N - len(col)
        fill = [rng.choice(BASIC) if rng else UNKNOWN for _ in range(missing)]
        col = fill + col
        for r in range(N):
            g[r][c] = col[r]
