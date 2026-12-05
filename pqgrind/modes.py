"""Game modes: rule switches plus how a simulated move is scored."""
from __future__ import annotations

from .board import N, Result, Rules, Grid, simulate, valid_moves


class Forge:
    name = "forge"
    rules = Rules(line_clear_on_4=True, same_clear_on_5=True, reset_on_anvil=True)

    def __init__(self, target: int = 21):
        self.target = target

    def score(self, res: Result, depth2: bool = True) -> float:
        if res.reset or res.anvils:
            return 1000.0 * res.anvils
        s = res.cleared * 0.5 + (250 if res.heroic else 0)  # heroic spawns an anvil
        moves = valid_moves(res.grid, self.rules)
        if not moves:
            return s - 5000
        s += 3 * min(len(moves), 10)
        if depth2:
            # how many anvils can the next move take on this board (unknown refill)?
            best = max((simulate(res.grid, m, self.rules).anvils for m in moves), default=0)
            s += 400 * best
        return s


class Research:
    """remaining: points still needed per category, e.g. {"G":260,"R":159,"Y":82,"B":349,"L":28}."""
    name = "research"
    rules = Rules(scrolls_on_4_5=True, heroic_clears="PCSX")

    def __init__(self, remaining: dict[str, int]):
        self.remaining = {k: v for k, v in remaining.items() if v > 0}

    def on_step(self, res: Result, grid: Grid):
        # category completed during the cascade -> all such gems leave the board
        done = {k for k, rem in self.remaining.items() if res.gains.get(k, 0) >= rem}
        return {(r, c) for r in range(N) for c in range(N) if grid[r][c] in done} if done else set()

    def score(self, res: Result, depth2: bool = False) -> float:
        s = 0.0
        for k, rem in self.remaining.items():
            got = min(res.gains.get(k, 0), rem)
            s += 100.0 * got / rem          # relative progress, scarce categories weigh more
            if got >= rem:
                s += 50
        if "L" in self.remaining:
            s += 50.0 * min(res.scrolls_made, self.remaining["L"]) / self.remaining["L"]
        moves = valid_moves(res.grid, self.rules)
        if not moves:
            return s - 5000
        return s + 0.5 * min(len(moves), 10)

    def apply(self, gains: dict[str, int]):
        for k, v in gains.items():
            if k in self.remaining:
                self.remaining[k] = max(0, self.remaining[k] - v)
        self.remaining = {k: v for k, v in self.remaining.items() if v > 0}

    @property
    def done(self) -> bool:
        return not self.remaining


def parse_targets(text: str) -> dict[str, int]:
    out = {}
    for part in text.split(","):
        k, v = part.split("=")
        out[k.strip().upper()] = int(v)
    return out
