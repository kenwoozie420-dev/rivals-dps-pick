"""Score heroes against an enemy team using meta stats plus matchup rules."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

TIER_BONUS = {"S+": 1.0, "S": 0.7, "A": 0.4, "B": 0.1, "C": -0.2, "D": -0.5}
PRIOR_GAMES = 2000  # small samples get pulled toward 50% win rate
TAG_WEIGHT = 0.5
HERO_WEIGHT = 1.0
COMP_STYLES = ("dive", "brawl", "poke")
POOL_BONUS = 0.75  # heroes you actually play get a nudge up


@dataclass
class Suggestion:
    slug: str
    name: str
    score: float
    meta_score: float
    counter_score: float
    reasons: list[str] = field(default_factory=list)
    confidence: str = "medium"


def adjusted_winrate(stats: dict) -> float:
    games = stats.get("games", 0)
    return (stats["winrate"] * games + 50.0 * PRIOR_GAMES) / (games + PRIOR_GAMES)


def meta_score(stats: dict | None) -> float:
    if not stats:
        return 0.0
    return (adjusted_winrate(stats) - 50.0) / 2.0 + TIER_BONUS.get(stats.get("tier", "C"), 0.0)


def describe_comp(enemies: list[dict]) -> str:
    """A short label like 'Dive comp (3 divers)'."""
    if not enemies:
        return "No enemy heroes entered"
    counts = Counter(t for h in enemies for t in h["tags"] if t in COMP_STYLES)
    flyers = sum("flyer" in h["tags"] for h in enemies)
    if not counts:
        label = "Mixed comp"
    else:
        style, n = counts.most_common(1)[0]
        label = f"{style.capitalize()} comp ({n} {style} heroes)"
    if flyers >= 2:
        label += f", {flyers} flyers"
    return label


def counter_score(hero: dict, enemies: list[dict]) -> tuple[float, list[str]]:
    if not enemies:
        return 0.0, []
    total = 0.0
    good: Counter = Counter()
    bad: Counter = Counter()
    for e in enemies:
        if e["slug"] in hero.get("strong_vs", []):
            total += HERO_WEIGHT
            good[e["name"]] += 1
        if e["slug"] in hero.get("weak_vs", []):
            total -= HERO_WEIGHT
            bad[e["name"]] += 1
        for t in e["tags"]:
            if t in hero.get("strong_vs_tags", []):
                total += TAG_WEIGHT
                good[t] += 1
            if t in hero.get("weak_vs_tags", []):
                total -= TAG_WEIGHT
                bad[t] += 1
    reasons = []
    if good:
        reasons.append("good vs " + ", ".join(_fmt(k, v) for k, v in good.most_common(3)))
    if bad:
        reasons.append("weak vs " + ", ".join(_fmt(k, v) for k, v in bad.most_common(3)))
    return total / len(enemies) * 2, reasons  # scale so a strong matchup is ~+1..+2


def _fmt(key: str, n: int) -> str:
    return f"{key} x{n}" if n > 1 else key


def suggest(heroes: list[dict], meta: dict, enemy: list[str], bans: list[str],
            allies: list[str] | None = None, role: str = "duelist",
            counter_weight: float = 1.5, top: int = 5, pool: list[str] | None = None,
            only_pool: bool = False) -> list[Suggestion]:
    """Rank available heroes of `role` against the enemy team.

    Banned heroes and heroes already on your team are skipped. The enemy
    picking a hero does not block you from picking it too.
    """
    by_slug = {h["slug"]: h for h in heroes}
    enemies = [by_slug[s] for s in enemy if s in by_slug]
    blocked = set(bans) | set(allies or [])
    stats = meta.get("heroes", {})
    out = []
    for h in heroes:
        if h["role"] != role or h["slug"] in blocked:
            continue
        in_pool = bool(pool) and h["slug"] in pool
        if only_pool and pool and not in_pool:
            continue
        st = stats.get(h["slug"])
        m = meta_score(st)
        c, reasons = counter_score(h, enemies)
        if st:
            reasons.insert(0, f"{st['tier']} tier, {st['winrate']:.1f}% WR")
        else:
            reasons.insert(0, "no meta data")
        bonus = POOL_BONUS if in_pool else 0.0
        if in_pool:
            reasons.insert(1, "in your hero pool")
        out.append(Suggestion(h["slug"], h["name"], m + counter_weight * c + bonus, m, c,
                              reasons, h.get("confidence", "medium")))
    out.sort(key=lambda s: s.score, reverse=True)
    return out[:top]
