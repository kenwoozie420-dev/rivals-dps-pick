"""Opt-in: fill both teams from the in-game Tab scoreboard.

How it works, and what it never does:
- It only checks whether Tab is held down (GetAsyncKeyState, the same way the show/hide key works)
  and whether the window in front is Marvel Rivals (its window title).
- While Tab is held it takes a normal screenshot of the monitor, like OBS or Print Screen would,
  crops the 12 portrait slots of the scoreboard and compares them with the hero portraits the
  app already ships with.
- It never reads the game's memory, files or network traffic, and never sends input to the game.

Off by default: NetEase hasn't said whether automatic screen reading is allowed, so the user turns it
on in Settings knowing the risk.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage

VK_TAB = 0x09
POLL_MS = 50
HOLD_MS = 350          # wait this long after Tab goes down so the scoreboard has appeared
REPEAT_MS = 2000       # while Tab stays held, read again this often
GAME_TITLES = ("marvel rivals", "marvel-win64")
SIG = 12               # portraits are compared at SIG x SIG pixels
MAX_DIST = 60.0        # mean per-channel difference above which a slot counts as "not sure"
MIN_DETAIL = 15.0      # a slot this flat (std dev of its pixels) is empty, not a portrait


@dataclass
class Layout:
    """Where the 12 portraits are, as fractions of the screen (so it works at any resolution)."""
    allies: list[tuple[float, float, float, float]]   # x, y, w, h for each of your 6 slots
    enemies: list[tuple[float, float, float, float]]
    me: int | None = None  # which of the 6 ally slots is you, when the scoreboard always puts you there

    @classmethod
    def load(cls, path: Path) -> "Layout | None":
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return cls([tuple(r) for r in d["allies"]], [tuple(r) for r in d["enemies"]], d.get("me"))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save(self, path: Path):
        path.write_text(json.dumps({"allies": self.allies, "enemies": self.enemies, "me": self.me}, indent=1),
                        encoding="utf-8")


def _signature(img: QImage) -> list[int]:
    small = img.convertToFormat(QImage.Format_RGB888).scaled(SIG, SIG, Qt.IgnoreAspectRatio,
                                                             Qt.SmoothTransformation)
    out = []
    for y in range(SIG):
        for x in range(SIG):
            c = small.pixelColor(x, y)
            out += (c.red(), c.green(), c.blue())
    return out


class Matcher:
    """Nearest bundled portrait for a cropped scoreboard slot."""

    def __init__(self, portraits: dict[str, QImage]):
        self.refs = {slug: _signature(img) for slug, img in portraits.items() if not img.isNull()}

    def match(self, crop: QImage, exclude: set[str] = frozenset()) -> tuple[str | None, float]:
        sig = _signature(crop)
        mean = sum(sig) / len(sig)
        if (sum((v - mean) ** 2 for v in sig) / len(sig)) ** 0.5 < MIN_DETAIL:
            return None, float("inf")
        best, best_d = None, float("inf")
        for slug, ref in self.refs.items():
            if slug in exclude:
                continue
            d = sum(abs(a - b) for a, b in zip(sig, ref)) / len(sig)
            if d < best_d:
                best, best_d = slug, d
        return (best if best_d <= MAX_DIST else None), best_d


def crop(img: QImage, rect: tuple[float, float, float, float]) -> QImage:
    x, y, w, h = rect
    W, H = img.width(), img.height()
    return img.copy(QRect(round(x * W), round(y * H), max(1, round(w * W)), max(1, round(h * H))))


@dataclass
class Reading:
    me: str | None          # your hero, when the layout knows your slot
    allies: list[str]       # your teammates (without you when known)
    enemies: list[str]

    @property
    def found(self) -> int:
        return len(self.allies) + len(self.enemies) + (1 if self.me else 0)


def read(img: QImage, layout: Layout, matcher: Matcher) -> Reading:
    """Heroes found on both teams, in slot order. Slots the matcher isn't sure about are skipped."""
    teams = []
    me = None
    for side, rects in (("ally", layout.allies), ("enemy", layout.enemies)):
        team: list[str] = []
        for i, r in enumerate(rects):
            slug, _ = matcher.match(crop(img, r), exclude=set(team))
            if not slug:
                continue
            if side == "ally" and i == layout.me:
                me = slug
            else:
                team.append(slug)
        teams.append(team)
    return Reading(me, teams[0], teams[1])


def grab_screen() -> QImage:
    screen = QGuiApplication.primaryScreen()
    return screen.grabWindow(0).toImage() if screen else QImage()


def game_in_front() -> bool:
    if not sys.platform.startswith("win"):
        return False
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return any(t in buf.value.lower() for t in GAME_TITLES)


class TabWatcher(QObject):
    """Calls on_capture(image) while Tab is held in the game: once after HOLD_MS, then every REPEAT_MS."""

    def __init__(self, on_capture: Callable[[QImage], None], parent: QObject | None = None,
                 grab: Callable[[], QImage] = grab_screen, in_game: Callable[[], bool] = game_in_front):
        super().__init__(parent)
        self.on_capture = on_capture
        self.grab = grab
        self.in_game = in_game
        self.down_since: float | None = None
        self.last_shot = float("-inf")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self._state = None
        if sys.platform.startswith("win"):
            import ctypes
            self._state = ctypes.windll.user32.GetAsyncKeyState

    def start(self):
        if self._state:
            self.timer.start(POLL_MS)

    def stop(self):
        self.timer.stop()
        self.down_since = None

    def _poll(self, now: float | None = None):
        now = time.monotonic() if now is None else now
        pressed = bool(self._state and self._state(VK_TAB) & 0x8000)
        if not pressed:
            self.down_since = None
            return
        if self.down_since is None:
            self.down_since = now
            return
        held = (now - self.down_since) * 1000
        if held >= HOLD_MS and (now - self.last_shot) * 1000 >= REPEAT_MS and self.in_game():
            self.last_shot = now
            self.on_capture(self.grab())

    def feed(self, pressed: bool, now: float):
        """Drive the watcher by hand (tests)."""
        self._state = lambda _vk: 0x8000 if pressed else 0
        self._poll(now)


def save_capture(folder: Path, img: QImage, keep: int = 5) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("tab-%Y%m%d-%H%M%S.png")
    img.save(str(path))
    for old in sorted(folder.glob("tab-*.png"))[:-keep]:
        old.unlink(missing_ok=True)
    return path
