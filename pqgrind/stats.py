"""SQLite stats: one row per attempt, one row per move."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, mode TEXT, started REAL, ended REAL,
  result TEXT, moves INTEGER DEFAULT 0, anvils INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS moves(
  attempt_id INTEGER, n INTEGER, ts REAL, move TEXT, score REAL,
  anvils INTEGER, board TEXT);
"""


class Stats:
    def __init__(self, path: str | Path = "stats.sqlite"):
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def start(self, mode: str) -> int:
        cur = self.db.execute("INSERT INTO attempts(mode, started) VALUES(?, ?)", (mode, time.time()))
        self.db.commit()
        return cur.lastrowid

    def move(self, attempt: int, n: int, move, score: float, anvils: int, board: str):
        self.db.execute("INSERT INTO moves VALUES(?,?,?,?,?,?,?)",
                        (attempt, n, time.time(), str(move), score, anvils, board))
        self.db.execute("UPDATE attempts SET moves=?, anvils=anvils+? WHERE id=?", (n, anvils, attempt))
        self.db.commit()

    def set_anvils(self, attempt: int, n: int, got: int, total: int):
        """Record anvils observed after move n (known only once the next board is read)."""
        self.db.execute("UPDATE moves SET anvils=? WHERE attempt_id=? AND n=?", (got, attempt, n))
        self.db.execute("UPDATE attempts SET anvils=? WHERE id=?", (total, attempt))
        self.db.commit()

    def end(self, attempt: int, result: str):
        self.db.execute("UPDATE attempts SET ended=?, result=? WHERE id=?", (time.time(), result, attempt))
        self.db.commit()

    def report(self, mode: str | None = None) -> str:
        w, p = ("WHERE mode=?", (mode,)) if mode else ("", ())
        q = self.db.execute
        lines = []
        for m, n, wins, mv, an, dur in q(
                f"SELECT mode, COUNT(*), SUM(result='win'), AVG(moves), AVG(anvils), "
                f"AVG(ended-started) FROM attempts {w} GROUP BY mode", p).fetchall():
            lines.append(f"[{m}] attempts={n} wins={wins or 0} "
                         f"win_rate={100 * (wins or 0) / n:.1f}% avg_moves={mv or 0:.1f} "
                         f"avg_anvils={an or 0:.2f} avg_duration={(dur or 0) / 60:.1f}min")
            first_win = q("SELECT MIN(id) FROM attempts WHERE mode=? AND result='win'", (m,)).fetchone()[0]
            if first_win:
                k = q("SELECT COUNT(*) FROM attempts WHERE mode=? AND id<=?", (m, first_win)).fetchone()[0]
                lines.append(f"  attempts until first win: {k}")
            tot, hit = q("SELECT COUNT(*), SUM(mv.anvils>0) FROM moves mv JOIN attempts a "
                         "ON a.id=mv.attempt_id WHERE a.mode=?", (m,)).fetchone()
            if tot:
                lines.append(f"  anvil chance per move: {100 * (hit or 0) / tot:.2f}% ({hit or 0}/{tot})")
            gap = q("SELECT AVG(f) FROM (SELECT MIN(mv.n) f FROM moves mv JOIN attempts a "
                    "ON a.id=mv.attempt_id WHERE a.mode=? AND mv.anvils>0 GROUP BY mv.attempt_id)",
                    (m,)).fetchone()[0]
            if gap:
                lines.append(f"  avg moves to first anvil: {gap:.1f}")
        return "\n".join(lines) or "no attempts recorded"
