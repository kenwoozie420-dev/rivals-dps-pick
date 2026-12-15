"""Hero portraits (the in-game hero select icons).

Lookup order for each hero:
1. A file you drop in %APPDATA%\\RivalsDPSPick\\portraits\\<slug>.png (always wins)
2. The portrait bundled with the app (rivals_pick/data/portraits)
3. For heroes newer than the app: a cached or fresh download from the Marvel Rivals wiki
If all fail, the UI draws a colored tile with the hero's initials.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

WIKI_API = "https://marvelrivals.fandom.com/api.php"
USER_AGENT = "RivalsDPSPick/0.2 (desktop helper; caches portraits)"
BUNDLED = Path(__file__).resolve().parent / "data" / "portraits"
SEARCH_PATTERNS = ("{name} DEFAULT Table Icon", "{name} Default Costume LoC Icon", "Hero Card {name}", "{name} icon")


def portrait_dir(user_dir: Path) -> Path:
    d = user_dir / "portraits"
    d.mkdir(parents=True, exist_ok=True)
    return d


def local_portrait(folder: Path, slug: str, bundled: Path | None = BUNDLED) -> Path | None:
    for name in (f"{slug}.png", f"{slug}.jpg", f"{slug}.webp"):
        p = folder / name
        if p.exists() and p.stat().st_size > 0:
            return p
    b = bundled / f"{slug}.png" if bundled else None
    if b and b.exists():
        return b
    p = folder / f"{slug}.img"
    return p if p.exists() and p.stat().st_size > 0 else None


def _get(url: str, timeout: float = 10) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/png,image/*,application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def pick_image(results: dict, name: str) -> str | None:
    """From a MediaWiki imageinfo response, pick the best thumbnail URL for `name`."""
    pages = sorted((results.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    want = name.lower()
    best = None
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        url = info.get("thumburl") or info.get("url")
        if not url:
            continue
        title = p.get("title", "").lower()
        if want in title:
            return url
        best = best or url
    return best


def find_portrait_url(name: str, get=_get) -> str | None:
    for pattern in SEARCH_PATTERNS:
        query = {
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
            "gsrsearch": pattern.format(name=name), "gsrlimit": "5",
            "prop": "imageinfo", "iiprop": "url", "iiurlwidth": "160",
        }
        data = json.loads(get(WIKI_API + "?" + urllib.parse.urlencode(query)))
        url = pick_image(data, name)
        if url:
            return url
    return None


def download_portrait(folder: Path, slug: str, wiki_name: str, get=_get) -> Path | None:
    """Fetch and cache one portrait. Returns the file, or None if not found."""
    existing = local_portrait(folder, slug, bundled=None)
    if existing:
        return existing
    url = find_portrait_url(wiki_name, get)
    if not url:
        return None
    data = get(url)
    if len(data) < 200:
        return None
    path = folder / f"{slug}.img"
    path.write_bytes(data)
    return path
