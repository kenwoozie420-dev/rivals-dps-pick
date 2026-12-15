"""Your own match history: what you played, against what, and whether you won.

Stored locally as one JSON object per line in %APPDATA%\\RivalsDPSPick\\history.jsonl.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

MIN_GAMES = 3          # personal record starts to count after this many games on a hero
PERSONAL_WEIGHT = 2.0  # +-1.0 at most for a 100% / 0% record


class History:
    def __init__(self, path: Path):
        self.path = path
        self.matches: list[dict] = []
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    self.matches.append(json.loads(line))
                except ValueError:
                    continue

    def record(self, played: str | None, won: bool | None, allies: list[str], enemies: list[str], bans: list[str],
               enemy_style: str, mode: str | None = None, map_name: str | None = None, auto: bool = False) -> dict:
        """Save one match. won=None means the result isn't known yet (saved automatically); set it later
        with set_result."""
        m = {"t": int(time.time()), "played": played, "won": won, "allies": allies, "enemies": enemies,
             "bans": bans, "style": enemy_style}
        if mode:
            m["mode"] = mode
        if map_name:
            m["map"] = map_name
        if auto:
            m["auto"] = True
        self.matches.append(m)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(m) + "\n")
        return m

    def set_result(self, index: int, won: bool | None):
        """Change the result of a saved match (index into self.matches) and rewrite the file."""
        self.matches[index]["won"] = won
        self._rewrite()

    def _rewrite(self):
        tmp = self.path.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(m) + "\n" for m in self.matches), encoding="utf-8")
        tmp.replace(self.path)

    def recent(self, n: int = 10) -> list[tuple[int, dict]]:
        """The last n matches, newest first, with their index."""
        return [(i, self.matches[i]) for i in range(len(self.matches) - 1, max(-1, len(self.matches) - 1 - n), -1)]

    def reset(self):
        """Delete all saved matches (keeps a .bak copy of the old file)."""
        if self.path.exists():
            self.path.replace(self.path.with_suffix(".jsonl.bak"))
        self.matches = []

    def hero_record(self, slug: str, since: int = 0) -> tuple[int, int]:
        ms = [m for m in self.matches if m.get("played") == slug and m.get("t", 0) >= since
              and m.get("won") is not None]
        w = sum(1 for m in ms if m["won"])
        return w, len(ms) - w

    def personal_bonus(self, slug: str) -> float:
        return record_bonus(*self.hero_record(slug))


    def summary(self) -> dict:
        """Totals, per hero and per enemy comp style, best first."""
        by_hero: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        by_style: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        by_map: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        done = [m for m in self.matches if m.get("won") is not None]
        for m in done:
            idx = 0 if m["won"] else 1
            if m.get("played"):
                by_hero[m["played"]][idx] += 1
            by_style[m.get("style") or "Unknown"][idx] += 1
            if m.get("map") or m.get("mode"):
                by_map[m.get("map") or m["mode"].capitalize()][idx] += 1
        order = lambda d: sorted(d.items(), key=lambda kv: (-(kv[1][0] + kv[1][1]), -kv[1][0]))
        wins = sum(1 for m in done if m["won"])
        return {"wins": wins, "losses": len(done) - wins, "heroes": order(by_hero), "styles": order(by_style),
                "maps": order(by_map), "unknown": len(self.matches) - len(done)}


def comp_style(label: str) -> str:
    """'2-2-2  ·  Dive comp (3 dive heroes)' -> 'Dive comp'; 'Triple tank (3-1-2)  ·  ...' -> 'Triple tank'."""
    parts = [p.strip() for p in label.split("·")]
    names = []
    for p in parts:
        word = p.split("(")[0].strip()
        if word and not word[0].isdigit():
            names.append(word.split(",")[0])
    return " + ".join(names) or "Mixed"


def record_bonus(w: int, l: int) -> float:
    """Score nudge from your own record on a hero: 0 under MIN_GAMES games, up to +/-1."""
    n = w + l
    if n < MIN_GAMES:
        return 0.0
    return (w / n - 0.5) * PERSONAL_WEIGHT
