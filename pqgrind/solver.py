"""Pick a move: Monte Carlo over random refills, scored by the active mode."""
from __future__ import annotations

import random
from dataclasses import dataclass

from .board import Grid, Move, simulate, valid_moves


@dataclass
class Choice:
    move: Move
    score: float
    expected: dict  # deterministic part of the move (refill unknown)


def rank(grid: Grid, mode, samples: int = 12, seed: int | None = None) -> list[Choice]:
    rng = random.Random(seed)
    on_step = getattr(mode, "on_step", None)
    out = []
    for mv in valid_moves(grid, mode.rules):
        total = 0.0
        for i in range(samples):
            res = simulate(grid, mv, mode.rules, rng, on_step)
            total += mode.score(res, depth2=(i < 3))
        det = simulate(grid, mv, mode.rules, None, on_step)
        out.append(Choice(mv, total / samples, {"gains": det.gains, "anvils": det.anvils,
                                               "scrolls": det.scrolls_made}))
    out.sort(key=lambda c: c.score, reverse=True)
    return out
