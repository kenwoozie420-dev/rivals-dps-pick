"""Your rivalsdata.com profile (public page) and your hero pool.

The public profile page shows name, rank and season record. Per-hero stats are
only served by the site's private, bot-protected API, so the app doesn't use
them: instead you star the heroes you play (your hero pool) in the app.
"""
from __future__ import annotations

import html
import json
import re
import urllib.request
from pathlib import Path

from .scraper import USER_AGENT

PROFILE_URL = "https://rivalsdata.com/player/{uid}"
RANKS = ("Bronze", "Silver", "Gold", "Platinum", "Diamond", "Grandmaster", "Celestial", "Eternity", "One Above All")
_UID = re.compile(r"(?:player/)?(\d{6,12})\b")


def parse_uid(text: str) -> str | None:
    """Accept a bare UID or a rivalsdata.com/player/<uid> link."""
    m = _UID.search(text.strip())
    return m.group(1) if m else None


def _text(page: str) -> str:
    page = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def parse_profile(page: str) -> dict:
    out: dict = {}
    m = re.search(r"<title[^>]*>([^<]*)</title>", page)
    title = html.unescape(m.group(1)) if m else ""
    m = re.match(r"\s*(.+?)['\u2019]s Marvel Rivals Tracker", title)
    if m:
        out["name"] = m.group(1).strip()
    text = _text(page)
    m = re.search(r"\b(" + "|".join(RANKS) + r")(?:\s+([1-3]))?\s+([\d,]+)\s*RS\b", text)
    if m:
        out["rank"] = m.group(1) + (f" {m.group(2)}" if m.group(2) else "")
    m = re.search(r"\b(\d{1,3})\s*%\s*WR\b", text)
    if m:
        out["winrate"] = int(m.group(1))
    m = re.search(r"\b(\d+)\s*W\s*-\s*(\d+)\s*L\b", text)
    if m:
        out["wins"], out["losses"] = int(m.group(1)), int(m.group(2))
    return out


def fetch_profile(uid: str, timeout: float = 15) -> dict:
    req = urllib.request.Request(PROFILE_URL.format(uid=uid), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        prof = parse_profile(resp.read().decode("utf-8", errors="replace"))
    if "name" not in prof:
        raise ValueError("profile not found")
    prof["uid"] = uid
    return prof


_MATCHES = re.compile(r"(\d[\d,.]*)\s*(?:matches|games|played|meciuri)", re.I)


def heroes_in_text(text: str, heroes: list[dict], limit: int = 12) -> list[tuple[str, int | None]]:
    """Find heroes in text copied from a profile page (Ctrl+A, Ctrl+C in the browser).

    Returns [(slug, matches or None)], most played first when match counts are found next to
    the names, otherwise in the order the page lists them (profile pages list most played first).
    """
    norm = lambda x: re.sub(r"\s+", " ", x.replace("&amp;", "&")).strip().lower()
    low = norm(text)
    names = sorted(((norm(h["name"]), h["slug"]) for h in heroes), key=lambda t: -len(t[0]))
    found: dict[str, tuple[int, int | None]] = {}
    taken: list[tuple[int, int]] = []
    for name, slug in names:
        for m in re.finditer(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low):
            a, b = m.span()
            if any(a < y and x < b for x, y in taken):  # inside a longer name ("The Thing" vs "Thing")
                continue
            taken.append((a, b))
            if slug not in found:
                cnt = _MATCHES.search(low[b:b + 80])
                n = int(re.sub(r"[,.]", "", cnt.group(1))) if cnt else None
                found[slug] = (a, n)
    order = sorted(found.items(), key=lambda kv: kv[1][0])
    if sum(1 for _, (_, n) in order if n) >= max(2, len(order) // 2):
        order.sort(key=lambda kv: -(kv[1][1] or 0))
    return [(slug, n) for slug, (_, n) in order[:limit]]


def _key(x: str) -> str:
    return re.sub(r"[^a-z0-9]", "", x.lower())


def heroes_in_html(page: str, heroes: list[dict]) -> list[str]:
    """Heroes shown as icons in copied HTML, in page order, using img alt/title/src and link hrefs.

    Names and slugs are matched loosely ("star-lord", "Star_Lord", "starlord.png").
    """
    keys = {}
    for h in heroes:
        for k in (h["name"], h["slug"], h.get("wiki_name", "")):
            if _key(k):
                keys[_key(k)] = h["slug"]
    for k, slug in ICON_ALIASES.items():
        if slug in {h["slug"] for h in heroes}:
            keys.setdefault(k, slug)
    longest = sorted(keys, key=len, reverse=True)
    out: list[str] = []
    attrs = re.findall(r'(?:alt|title|src|href|aria-label)\s*=\s*"([^"]*)"', page, re.I)
    for a in attrs:
        a = html.unescape(a)
        parts = [a] + re.split(r"[/?#=&]", a)  # whole value and URL path pieces
        hit = None
        for part in parts:
            k = _key(re.sub(r"\.(png|webp|jpe?g|svg|avif)$", "", part, flags=re.I))
            if k in keys:
                hit = keys[k]
                break
        if hit is None:  # e.g. "storm-portrait", "hero_storm_icon"
            k = _key(a.rsplit("/", 1)[-1])
            hit = next((keys[x] for x in longest if len(x) >= 4 and x in k), None)
        if hit and hit not in out:
            out.append(hit)
    return out


# "Crosshairs" and "Heroes" also appear in the site's top menu, so only markers that come after the
# Heroes card are used as its end.
_SECTION_END = ("Played with", "Update Matches", "Filter by mode")
# rivalsdata icon names (/assets/heroes/<name>.webp) that could differ from our slugs
ICON_ALIASES = {"hulk": "bruce-banner", "deadpool": "dpspool"}


def heroes_section(page: str) -> str:
    """The profile's 'Heroes' card only: from the last 'Heroes' heading before 'Played with'.

    Works for both the copied text and the copied HTML. The page also has 'Heroes' in the top menu,
    the overview W-L, teammates' avatars and one hero icon per match, which must be left out.
    """
    end = next((i for i in (page.find(e) for e in _SECTION_END) if i >= 0), len(page))
    start = page.rfind("Heroes", 0, end)
    return page[start + len("Heroes"):end] if start >= 0 else ""


def heroes_section_records(text: str) -> list[tuple[int, int]]:
    """W-L pairs of the profile's Heroes list, in order."""
    body = heroes_section(text)
    return [(int(w), int(l)) for w, l in re.findall(r"(\d+)W\s*-\s*(\d+)L", body)]


class Settings:
    """Small JSON settings file: profile UID, cached profile, hero pool."""

    def __init__(self, path: Path):
        self.path = path
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("pool", [])

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=1), encoding="utf-8")

    @property
    def pool(self) -> list[str]:
        return self.data["pool"]

    def toggle_pool(self, slug: str):
        if slug in self.pool:
            self.pool.remove(slug)
        else:
            self.pool.append(slug)
        self.save()
