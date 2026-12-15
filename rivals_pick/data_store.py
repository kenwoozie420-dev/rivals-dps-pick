"""Loading hero definitions and meta stats, with a per-user editable copy."""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

PACKAGE_DATA = Path(__file__).resolve().parent / "data"
APP_NAME = "RivalsDPSPick"


def user_dir() -> Path:
    """Folder for the user's editable hero file and the meta cache."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_heroes(directory: Path | None = None) -> list[dict]:
    """Return the hero list. The user's copy wins so their counter edits stick."""
    directory = directory or user_dir()
    user_file = directory / "heroes.json"
    bundled = PACKAGE_DATA / "heroes.json"
    if not user_file.exists():
        shutil.copyfile(bundled, user_file)
    try:
        heroes = json.loads(user_file.read_text(encoding="utf-8"))["heroes"]
    except (OSError, ValueError, KeyError):
        heroes = json.loads(bundled.read_text(encoding="utf-8"))["heroes"]
    # Heroes added in a newer bundled file but missing from the user's copy.
    known = {h["slug"] for h in heroes}
    for h in json.loads(bundled.read_text(encoding="utf-8"))["heroes"]:
        if h["slug"] not in known:
            heroes.append(h)
    return heroes


def load_snapshot() -> dict:
    return json.loads((PACKAGE_DATA / "meta_snapshot.json").read_text(encoding="utf-8"))


def load_json(name: str, directory: Path | None = None) -> dict:
    """A bundled data file (teamups.json, maps.json). A copy in the user's folder wins if it parses."""
    bundled = json.loads((PACKAGE_DATA / name).read_text(encoding="utf-8"))
    if directory and (directory / name).exists():
        try:
            return json.loads((directory / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return bundled


def load_teamups(heroes: list[dict], directory: Path | None = None) -> list[dict]:
    """Team-Ups as [{"name", "heroes": [slug, slug]}]; "deadpool" expands to every Deadpool role."""
    slugs = {h["slug"] for h in heroes}
    pools = [s for s in ("dpspool", "tankpool", "stratpool") if s in slugs]
    out = []
    for t in load_json("teamups.json", directory).get("teamups", []):
        groups = [pools if s == "deadpool" else [s] for s in t.get("heroes", [])]
        if len(groups) < 2 or not all(g and all(s in slugs for s in g) for g in groups):
            continue
        out.append({"name": t["name"], "heroes": groups})
    return out


def load_maps(directory: Path | None = None) -> dict:
    return load_json("maps.json", directory)
