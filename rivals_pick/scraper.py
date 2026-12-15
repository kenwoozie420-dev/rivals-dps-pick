"""Fetch hero meta stats from rivalsdata.com's public stats page.

The site has no public API, so we read the same page a browser shows,
at most a few times a day, and cache the result. If anything fails we keep
using the last good cache, then the snapshot bundled with the app.
"""
from __future__ import annotations

import html
import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATS_URL = "https://rivalsdata.com/stats"
USER_AGENT = "RivalsDPSPick/0.1 (desktop helper; caches daily)"
MAX_AGE = timedelta(hours=6)
MIN_HEROES = 30  # fewer than this means the page layout changed

TIERS = ("S+", "S", "A", "B", "C", "D")
_LINK = re.compile(r'href="(?:https://rivalsdata\.com)?/heroes/([a-z0-9-]+)/stats"')
_TAG = re.compile(r"<[^>]+>")
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_GAMES = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{3,})(?![\d.%])")
_TIER = re.compile(r"(?<![A-Za-z])(S\+|S|A|B|C|D)(?![A-Za-z+])")


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub(" ", fragment))


def parse_stats_page(page: str) -> dict[str, dict]:
    """Parse hero rows out of the stats page HTML.

    Each hero row contains a link to /heroes/<slug>/stats; the tier and the
    win/pick/ban percentages plus the game count sit in the same row. We take
    the text between one hero link and the next and read the numbers from it.
    """
    matches = list(_LINK.finditer(page))
    out: dict[str, dict] = {}
    # Rows may link the hero more than once; group by consecutive slug.
    starts: list[tuple[str, int]] = []
    for m in matches:
        if not starts or starts[-1][0] != m.group(1):
            starts.append((m.group(1), m.start()))
    for i, (slug, start) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else min(len(page), start + 4000)
        row = _text(page[start:end])
        pcts = [float(x) for x in _PCT.findall(row)]
        if len(pcts) < 3 or slug in out:
            continue
        no_pct = _PCT.sub(" ", row)
        games = _GAMES.findall(no_pct)
        tier = _TIER.search(no_pct)
        out[slug] = {
            "tier": tier.group(1) if tier else "C",
            "winrate": pcts[0],
            "pickrate": pcts[1],
            "banrate": pcts[2],
            "games": int(games[-1].replace(",", "")) if games else 0,
        }
    return out


def fetch_stats(url: str = STATS_URL, timeout: float = 15) -> dict[str, dict]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        page = resp.read().decode("utf-8", errors="replace")
    stats = parse_stats_page(page)
    if len(stats) < MIN_HEROES:
        raise ValueError(f"only found {len(stats)} heroes on the page; layout may have changed")
    return stats


def get_meta(cache_file: Path, snapshot: dict, force: bool = False,
             fetch=fetch_stats) -> tuple[dict, str]:
    """Return (meta, status message). Meta has 'heroes', 'fetched_at', 'label'."""
    cached = None
    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
    if cached and not force:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(cached["fetched_at"])
        if age < MAX_AGE:
            return cached, f"Meta from rivalsdata.com, cached {_ago(age)}"
    try:
        stats = fetch()
        meta = {
            "source": STATS_URL,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "label": "Live from rivalsdata.com",
            "heroes": stats,
        }
        cache_file.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        return meta, f"Meta updated from rivalsdata.com ({len(stats)} heroes)"
    except Exception as e:  # network, parsing, anything: fall back quietly
        reason = type(e).__name__
        if getattr(e, "code", None) in (401, 403, 429):
            reason = "the site refused automatic access"
        if cached:
            return cached, f"Couldn't update ({reason}); using cache from {cached['fetched_at'][:10]}"
        return snapshot, f"Couldn't reach rivalsdata.com ({reason}); using bundled snapshot from {snapshot['fetched_at'][:10]}"


def tier_changes(old: dict, new: dict) -> list[tuple[str, str, str]]:
    """Heroes whose tier moved between two meta downloads: [(slug, old tier, new tier)], biggest moves first."""
    a, b = old.get("heroes") or {}, new.get("heroes") or {}
    rank = {t: i for i, t in enumerate(TIERS)}
    out = [(s, a[s].get("tier", "?"), b[s].get("tier", "?")) for s in b
           if s in a and a[s].get("tier") != b[s].get("tier")]
    out.sort(key=lambda t: -abs(rank.get(t[1], 3) - rank.get(t[2], 3)))
    return out


def _ago(delta: timedelta) -> str:
    mins = int(delta.total_seconds() // 60)
    return f"{mins} min ago" if mins < 90 else f"{mins // 60} h ago"
