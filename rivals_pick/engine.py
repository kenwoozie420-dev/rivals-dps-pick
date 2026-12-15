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


ROLE_ORDER = ("vanguard", "duelist", "strategist")
ROLE_SHORT = {"vanguard": "tank", "duelist": "DPS", "strategist": "support"}
ROLE_TAB = {"vanguard": "Tank", "duelist": "DPS", "strategist": "Support"}


def role_counts(team: list[dict]) -> dict[str, int]:
    c = Counter(h["role"] for h in team)
    return {r: c.get(r, 0) for r in ROLE_ORDER}


def role_shape(team: list[dict]) -> str:
    """'Triple tank (3-1-2)' or '2-2-2' style label (tank-DPS-support)."""
    c = role_counts(team)
    shape = "-".join(str(c[r]) for r in ROLE_ORDER)
    for r in ROLE_ORDER:
        if c[r] >= 3:
            word = {3: "Triple", 4: "Quad", 5: "Five", 6: "Six"}[min(c[r], 6)]
            return f"{word} {ROLE_SHORT[r]} ({shape})"
    return shape


# Extra nudges against lopsided comps: (enemy role, min count, hero test, reason)
COMP_RULES = [
    ("vanguard", 3, lambda h: "tank" in h.get("strong_vs_tags", []), "anti-tank vs triple tank"),
    ("strategist", 3, lambda h: "sustain" in h.get("strong_vs_tags", []) or "burst" in h["tags"],
     "burst/backline vs triple support"),
    ("duelist", 3, lambda h: "burst" in h["tags"] or "dive" in h.get("strong_vs_tags", []),
     "punishes squishy triple DPS"),
]
COMP_BONUS = 0.6


def comp_bonus(hero: dict, enemies: list[dict]) -> tuple[float, list[str]]:
    c = role_counts(enemies)
    total, reasons = 0.0, []
    for role, n, test, why in COMP_RULES:
        if c[role] >= n and test(hero):
            total += COMP_BONUS
            reasons.append(why)
    return total, reasons


def missing_roles(allies: list[dict]) -> list[str]:
    """With 2-2-2 as the baseline, the roles your team is shortest on, most missing first.

    Ties keep all of them (1-3-1 -> tank or support). DPS comes first on a tie.
    """
    if not allies:
        return []
    c = role_counts(allies)
    need = {r: 2 - c[r] for r in ROLE_ORDER}
    top = max(need.values())
    if top <= 0:
        return []
    return sorted((r for r in ROLE_ORDER if need[r] == top), key=lambda r: r != "duelist")


def missing_role(allies: list[dict]) -> str | None:
    roles = missing_roles(allies)
    return roles[0] if roles else None


def ban_suggestions(meta: dict, heroes: list[dict], exclude: list[str], top: int = 8) -> list[str]:
    """Most-banned heroes in the current meta, skipping ones already banned or picked."""
    stats = meta.get("heroes", {})
    known = {h["slug"] for h in heroes}
    ranked = sorted((s for s in stats if s in known and s not in exclude),
                    key=lambda s: stats[s].get("banrate", 0), reverse=True)
    return ranked[:top]


def describe_comp(enemies: list[dict]) -> str:
    """A short label like 'Triple tank (3-1-2) · Brawl comp'."""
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
    return f"{role_shape(enemies)}  ·  {label}"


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
            only_pool: bool = False, personal: dict[str, tuple[float, int, int]] | None = None
            ) -> list[Suggestion]:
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
        cb, cb_reasons = comp_bonus(h, enemies)
        reasons = cb_reasons + reasons
        if st:
            reasons.insert(0, f"{st['tier']} tier, {st['winrate']:.1f}% WR")
        else:
            reasons.insert(0, "no meta data")
        bonus = POOL_BONUS if in_pool else 0.0
        if in_pool:
            reasons.insert(1, "in your hero pool")
        if personal and h["slug"] in personal:
            pb, w, l = personal[h["slug"]]
            bonus += pb
            reasons.insert(1, f"you: {w}W {l}L")
        out.append(Suggestion(h["slug"], h["name"], m + counter_weight * (c + cb) + bonus, m, c,
                              reasons, h.get("confidence", "medium")))
    out.sort(key=lambda s: s.score, reverse=True)
    return out[:top]


ALIASES = {"cnd": "cloak-dagger", "c&d": "cloak-dagger", "jeff": "jeff-the-land-shark", "doc": "doctor-strange",
           "strange": "doctor-strange", "pool": "dpspool", "dp": "dpspool", "hulk": "bruce-banner",
           "banner": "bruce-banner", "punisher": "the-punisher", "thing": "the-thing", "hood": "the-hood"}


def match_heroes(heroes: list[dict], query: str) -> list[dict]:
    """Heroes matching a typed query, best first: alias, name start, word start, initials, anywhere."""
    q = query.strip().lower()
    if not q:
        return []
    ranked = []
    for h in heroes:
        name = h["name"].lower()
        words = [w for w in name.replace("-", " ").replace("(", " ").replace(")", " ").split() if w]
        initials = "".join(w[0] for w in words if w not in ("the",))
        if ALIASES.get(q) == h["slug"]:
            rank = 0
        elif name.startswith(q):
            rank = 1
        elif any(w.startswith(q) for w in words):
            rank = 2
        elif len(q) >= 2 and initials.startswith(q):
            rank = 3
        elif q in name:
            rank = 4
        else:
            continue
        ranked.append((rank, h["role"] != "duelist", name, h))
    ranked.sort(key=lambda t: t[:3])
    return [t[3] for t in ranked]
