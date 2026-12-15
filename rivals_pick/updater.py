"""In-app updates from the GitHub "latest" release.

Each build on main publishes RivalsDPSPick.exe to the release tagged `latest`
and records the commit it was built from. The app compares that commit with
the one baked into it (rivals_pick/_build.py, written by CI) and, if newer,
downloads the exe and swaps itself through a tiny batch file after it exits.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO = "kenwoozie420-dev/rivals-dps-pick"
RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/tags/latest"
ASSET = "RivalsDPSPick.exe"
# Plain release downloads aren't subject to the GitHub API's 60-requests-an-hour limit.
DOWNLOAD_BASE = f"https://github.com/{REPO}/releases/download/latest"
VERSION_URL = f"{DOWNLOAD_BASE}/version.txt"
EXE_URL = f"{DOWNLOAD_BASE}/{ASSET}"
USER_AGENT = "RivalsDPSPick-updater"

try:
    from ._build import BUILD_SHA  # written by the CI build
except ImportError:  # running from source
    BUILD_SHA = "dev"


@dataclass
class UpdateInfo:
    available: bool
    message: str
    url: str = ""
    sha: str = ""


def _get_json(url: str, timeout: float = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _get_text(url: str, timeout: float = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(200).decode("ascii", errors="replace").strip()


def check(current: str = BUILD_SHA, get_json=_get_json, get_text=_get_text) -> UpdateInfo:
    """Compare the build commit with the latest release. Uses the small version.txt file in
    the release first; falls back to the GitHub API if that file isn't there."""
    try:
        sha = get_text(VERSION_URL)[:7]
        if len(sha) == 7 and all(c in "0123456789abcdef" for c in sha):
            if current != "dev" and sha == current[:7]:
                return UpdateInfo(False, f"You're up to date ({sha})", EXE_URL, sha)
            return UpdateInfo(True, f"New version available ({sha})", EXE_URL, sha)
    except Exception:
        pass
    try:
        rel = get_json(RELEASE_API)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return UpdateInfo(False, "Can't see the release: the GitHub repo is private (see README › Updates)")
        if e.code in (403, 429):
            return UpdateInfo(False, "GitHub is limiting update checks right now; try again in an hour")
        return UpdateInfo(False, f"Update check failed (HTTP {e.code})")
    except Exception as e:
        return UpdateInfo(False, f"Update check failed ({type(e).__name__})")
    sha = (rel.get("target_commitish") or "")[:7]
    asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET), None)
    if not asset:
        return UpdateInfo(False, "No exe in the latest release yet")
    if current != "dev" and sha and sha == current[:7]:
        return UpdateInfo(False, f"You're up to date ({sha})", asset["browser_download_url"], sha)
    return UpdateInfo(True, f"New version available ({sha or 'latest'})", asset["browser_download_url"], sha)


def can_self_update() -> bool:
    return getattr(sys, "frozen", False) and sys.platform.startswith("win")


def download(url: str, dest: Path, timeout: float = 60) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as f:
        while chunk := resp.read(1 << 16):
            f.write(chunk)
    if dest.stat().st_size < 1_000_000:
        raise ValueError("download looks incomplete")
    return dest


def swap_script(pids: list[int], new_exe: Path, target: Path, log: Path) -> str:
    """Batch file: wait for the app (both onefile processes) to exit, replace the exe, start it again.

    Retries the move while Windows still holds the old file, logs every step, and if the
    old exe can't be replaced it starts the downloaded one directly so you still get the update.
    """
    waits = []
    for pid in pids:
        waits += [
            f":wait{pid}",
            f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul && (ping -n 2 127.0.0.1 >nul & goto wait{pid})',
        ]
    return "\r\n".join([
        "@echo off",
        f'echo update started %date% %time% > "{log}"',
        *waits,
        "set tries=0",
        ":move",
        f'move /y "{new_exe}" "{target}" >> "{log}" 2>&1 && goto start',
        "set /a tries+=1",
        f'if %tries% geq 30 (echo move failed, starting new exe from temp >> "{log}" & start "" "{new_exe}" & goto end)',
        "ping -n 2 127.0.0.1 >nul",
        "goto move",
        ":start",
        f'echo replaced, starting >> "{log}"',
        f'start "" "{target}"',
        ":end",
        'del "%~f0"',
    ]) + "\r\n"


def clean_env() -> dict:
    """Environment for the restarted exe: drop PyInstaller's private variables so the new
    onefile exe starts as a fresh app instead of reusing the old (deleted) temp folder."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def install(url: str) -> None:
    """Download the new exe and hand over to the swap script. The caller must then quit."""
    target = Path(sys.executable)
    tmp = Path(tempfile.gettempdir())
    new_exe = download(url, tmp / "RivalsDPSPick-new.exe")
    bat = tmp / "RivalsDPSPick-update.bat"
    log = tmp / "RivalsDPSPick-update.log"
    pids = [os.getpid()]
    if os.getppid() and os.getppid() != os.getpid():
        pids.append(os.getppid())  # the onefile bootloader holds the exe until it exits
    bat.write_text(swap_script(pids, new_exe, target, log), encoding="ascii")
    flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(["cmd", "/c", str(bat)], creationflags=flags, close_fds=True, env=clean_env(),
                     cwd=str(tmp))
