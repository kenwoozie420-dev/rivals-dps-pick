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
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage

VK_TAB = 0x09
MODIFIER_VKS = (0x12, 0x11, 0x5B, 0x5C)  # Alt, Ctrl, left/right Windows key
POLL_MS = 50
HOLD_MS = 350          # wait this long after Tab goes down so the scoreboard has appeared
REPEAT_MS = 2000       # while Tab stays held, read again this often
SCAN_MS = 600          # without a Tab key press seen, look for the scoreboard on screen this often
BADGE_ON, BADGE_OFF = 0.35, 0.1  # your row's gold badge: one row clearly yellow, the others not
GAME_TITLES = ("marvel rivals", "marvel-win64", "marvelrivals")
SIG = 12               # portraits are compared at SIG x SIG pixels (12x12 RGB)
# Distances are on the normalised signature. Measured on real 1728x1080 scoreboards: the same hero
# (alive, dead with a countdown, with or without ACE) stays under 0.22; two different heroes are 0.44+.
MAX_DIST = 0.32        # above this a slot counts as "not sure"
SAME_DIST = 0.06       # closer than this to a known look: nothing new to learn
HIDDEN_DIST = 0.5      # this close to the "?" silhouette: enemy hero not shown yet (real portraits: 0.79+)
MIN_DETAIL = 30.0      # flatter than this: no portrait (portraits measure 45+, "?" ~20, empty rows lower)
ICON_CROP = (0.2, 0.0, 0.75)  # x, y, size of the scoreboard's view inside the app's own portrait icons


@dataclass
class Layout:
    """Where the scoreboard's portraits are.

    Positions are in screen-height units, x measured from the screen's center: the scoreboard scales
    with the screen height and stays centered, so one layout fits 16:9, 16:10 and so on.
    Each rect is (x, y, w, h) of one whole portrait.
    """
    allies: list[tuple[float, float, float, float]]
    enemies: list[tuple[float, float, float, float]]
    me_probe: tuple[float, float, float, float] | None = None  # in row 1; the yellow badge marks your row
    row_pitch: float = 0.0
    hidden: list[float] | None = None  # signature of a "?" slot (enemy hero not shown yet)

    @classmethod
    def load(cls, path: Path) -> "Layout | None":
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return cls([tuple(r) for r in d["allies"]], [tuple(r) for r in d["enemies"]],
                       tuple(d["me_probe"]) if d.get("me_probe") else None, d.get("row_pitch", 0.0),
                       d.get("hidden"))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save(self, path: Path):
        path.write_text(json.dumps({"allies": self.allies, "enemies": self.enemies, "me_probe": self.me_probe,
                                    "row_pitch": self.row_pitch, "hidden": self.hidden}), encoding="utf-8")


def _mask(x: int, y: int) -> bool:
    """Cells of the SIG x SIG grid that are compared. Left out: the middle, where the respawn countdown
    of a dead hero is drawn, and the top-left corner, where the "ACE" badge goes."""
    cx, cy = (x + 0.5) / SIG, (y + 0.5) / SIG
    if 0.25 < cx < 0.72 and 0.15 < cy < 0.8:
        return False
    return not (cx < 0.35 and cy < 0.35)


CELLS = [(x, y) for y in range(SIG) for x in range(SIG) if _mask(x, y)]


def signature(img: QImage) -> list[float]:
    """Colors of the portrait's edge cells, with brightness and contrast evened out.

    Dead heroes are drawn darker and greyer with a number on top: the number sits in the masked middle,
    and the normalisation makes a darker portrait look the same as a bright one.
    """
    small = img.convertToFormat(QImage.Format_RGB888).scaled(SIG, SIG, Qt.IgnoreAspectRatio,
                                                             Qt.SmoothTransformation)
    px = [small.pixelColor(x, y) for x, y in CELLS]
    rgb = [(c.red(), c.green(), c.blue()) for c in px]
    n = len(rgb)
    means = [sum(c[k] for c in rgb) / n for k in range(3)]
    lum = [sum(c) / 3 for c in rgb]
    lm = sum(lum) / n
    sd = (sum((v - lm) ** 2 for v in lum) / n) ** 0.5 + 1e-6
    return [round((c[k] - means[k]) / sd, 3) for c in rgb for k in range(3)]


def detail(img: QImage) -> float:
    """Spread of brightness in a slot: an empty slot is nearly flat."""
    small = img.convertToFormat(QImage.Format_RGB888).scaled(8, 8)
    lum = [small.pixelColor(x, y).value() for y in range(8) for x in range(8)]
    m = sum(lum) / len(lum)
    return (sum((v - m) ** 2 for v in lum) / len(lum)) ** 0.5


def distance(a: list[float], b: list[float]) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


HIDDEN = "?"
EMPTY = "-"   # no player in that row (Practice, fewer players)


class Matcher:
    """Matches a portrait against the ones you taught it (Settings → Tab scoreboard).

    The scoreboard's portraits are different art from the app's icons (skins don't change them), so the
    app learns them from your own Tab screenshots: one confirmation per hero is enough.
    """

    def __init__(self, refs: list[tuple[str, list[float]]], hidden: list[float] | None = None):
        self.refs = list(refs)
        self.hidden = hidden

    def match(self, sig: list[float], exclude: set[str] = frozenset()) -> tuple[str | None, float]:
        """(slug, distance); slug is HIDDEN for a "?" slot and None when unsure."""
        best, best_d = None, float("inf")
        for slug, ref in self.refs:
            if slug in exclude:
                continue
            d = distance(sig, ref)
            if d < best_d:
                best, best_d = slug, d
        return (best if best_d <= MAX_DIST else None), best_d

    def guess(self, sig: list[float]) -> str | None:
        """Best-effort suggestion from the app's own icons, only to pre-fill the teach list."""
        pool = list(self.refs) + list(getattr(self, "icon_refs", {}).items())
        if not pool:
            return None
        d, slug = min((distance(sig, r), s) for s, r in pool)
        return slug if d < 0.8 else None

    def set_icons(self, icons: dict[str, QImage]):
        x, y, size = ICON_CROP
        self.icon_refs = {}
        for slug, img in icons.items():
            if img.isNull():
                continue
            W = img.width()
            self.icon_refs[slug] = signature(img.copy(QRect(round(x * W), round(y * W), round(size * W),
                                                            round(size * W))))

    def learn(self, slug: str, sig: list[float]) -> bool:
        """Remember this look of a hero. Returns False when an almost identical one is already known."""
        if any(s == slug and distance(sig, r) <= SAME_DIST for s, r in self.refs):
            return False
        self.refs.append((slug, sig))
        return True

    def save(self, path: Path):
        path.write_text(json.dumps({"refs": [{"slug": s, "sig": r} for s, r in self.refs]}), encoding="utf-8")

    @staticmethod
    def load_refs(path: Path) -> list[tuple[str, list[float]]]:
        try:
            return [(r["slug"], r["sig"]) for r in json.loads(path.read_text(encoding="utf-8"))["refs"]]
        except (OSError, ValueError, KeyError, TypeError):
            return []


VARIANTS = ("lord", "champion")
FILE_ALIASES = {"gorrthegodbutcher": "gorr", "cloakanddagger": "cloak-dagger", "cloakdagger": "cloak-dagger",
                "cloak": "cloak-dagger", "dagger": "cloak-dagger", "hulk": "bruce-banner",
                "herohulk": "bruce-banner", "monsterhulk": "bruce-banner", "deadpool": "dpspool"}
SUFFIX_RE = re.compile(r"[ _-]?(deluxe[ _-]?avatar|avatar|icon|portrait)$", re.I)
# Lord art (the bigger "Deluxe Avatar" pictures) is framed wider than the scoreboard square. Until a
# scoreboard screenshot of a Lord player pins the exact crop, several likely face crops are kept.
LORD_CROPS = [(0.025, 0.025, 0.95), (0.125, 0.04, 0.75), (0.2, 0.08, 0.6)]
AVATAR_CROP = (0.025, 0.025, 0.95)  # transparent in-game avatars: the scoreboard shows ~95 % of them
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def _key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def hero_from_filename(stem: str, heroes: list[dict]) -> tuple[str | None, str]:
    """"Hela-Lord" -> ("hela", "lord"), "Star-Lord" -> ("star-lord", "normal"), "Hela 2" -> ("hela", "normal")."""
    keys = {}
    for h in heroes:
        for k in (h["name"], h["slug"], h.get("wiki_name", "")):
            if _key(k):
                keys[_key(k)] = h["slug"]

    slugs = {h["slug"] for h in heroes}
    for alias, slug in FILE_ALIASES.items():
        if slug in slugs:
            keys.setdefault(alias, slug)
    stem = SUFFIX_RE.sub("", stem)

    def lookup(name: str) -> str | None:
        return keys.get(_key(name)) or keys.get(_key(name.rstrip("0123456789 _-()")))

    if lookup(stem):  # the whole name is a hero, e.g. "Star-Lord"
        return lookup(stem), "normal"
    for v in VARIANTS:
        for sep in "-_ ":
            if stem.lower().endswith(sep + v):
                return lookup(stem[: -len(v) - 1]), v
    return None, "normal"


def _prepare(img: QImage, crop_box: tuple[float, float, float] = AVATAR_CROP) -> QImage:
    """Transparent avatar files: put them on the scoreboard's dark blue and trim to what the
    scoreboard shows. Plain screenshots crops are used as they are."""
    if not img.hasAlphaChannel():
        return img
    from PySide6.QtGui import QPainter, QColor
    x, y, size = crop_box
    W, H = img.width(), img.height()
    out = QImage(round(size * W), round(size * H), QImage.Format_RGB32)
    out.fill(QColor("#1e2840"))
    p = QPainter(out)
    p.drawImage(0, 0, img, round(x * W), round(y * H), out.width(), out.height())
    p.end()
    return out


def load_icon_folder(folder: Path, heroes: list[dict]) -> tuple[list[tuple[str, list[float]]], list[str]]:
    """Scoreboard portraits from image files named after the hero ("Hela.png", "Hela-Lord.png",
    "Hela-Champion.gif"). Every frame of an animated file is used. Returns (refs, unrecognised file names)."""
    from PySide6.QtGui import QImageReader
    refs: list[tuple[str, list[float]]] = []
    bad: list[str] = []
    if not folder.is_dir():
        return refs, bad
    for f in sorted(folder.rglob("*")):
        if f.suffix.lower() not in IMAGE_EXT:
            continue
        slug, variant = hero_from_filename(f.stem, heroes)
        if not slug:
            bad.append(f.name)
            continue
        reader = QImageReader(str(f))
        frames = 0
        while frames < 24:
            img = reader.read()
            if img.isNull():
                break
            if frames % 3 == 0:  # a few frames of an animation are plenty
                boxes = LORD_CROPS if variant == "lord" and img.hasAlphaChannel() else [AVATAR_CROP]
                refs += [(slug, signature(_prepare(img, b))) for b in boxes]
            frames += 1
            if not reader.supportsAnimation() or not reader.canRead():
                break
    return refs, bad


# Name column next to each portrait (same units as Layout: screen heights, x from the center),
# measured on 1728x1080 scoreboards: your team's names start 251 px right of the portrait, the
# enemy's 190 px.
NAME_DX = {"ally": 251 / 1080, "enemy": 190 / 1080}
NAME_DY, NAME_W, NAME_H = 15 / 1080, 215 / 1080, 32 / 1080


def name_rect(layout: "Layout", side: str, row: int) -> tuple[float, float, float, float]:
    x, y, _w, _h = (layout.allies if side == "ally" else layout.enemies)[row]
    return (x + NAME_DX[side], y + NAME_DY, NAME_W, NAME_H)


def name_pngs(img: QImage, layout: "Layout") -> dict[str, list[bytes]]:
    """PNG bytes of each row's name, enlarged 2x for the OCR. Empty rows give b""."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    out: dict[str, list[bytes]] = {}
    for side in ("ally", "enemy"):
        out[side] = []
        for row in range(6):
            part = crop(img, name_rect(layout, side, row))
            if detail(part) < 12:
                out[side].append(b"")
                continue
            big = part.scaled(part.width() * 2, part.height() * 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            data = QByteArray()
            buf = QBuffer(data)
            buf.open(QIODevice.WriteOnly)
            big.save(buf, "PNG")
            out[side].append(bytes(data))
    return out


def to_pixels(img: QImage, rect: tuple[float, float, float, float], dy: float = 0.0) -> QRect:
    x, y, w, h = rect
    H = img.height()
    cx = img.width() / 2
    return QRect(round(cx + x * H), round((y + dy) * H), max(1, round(w * H)), max(1, round(h * H)))


def crop(img: QImage, rect: tuple[float, float, float, float]) -> QImage:
    return img.copy(to_pixels(img, rect))


def _yellow_share(img: QImage, r: QRect) -> float:
    small = img.copy(r).convertToFormat(QImage.Format_RGB888).scaled(16, 10)
    n = hits = 0
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            n += 1
            hits += c.red() > 170 and c.green() > 150 and c.blue() < 110
    return hits / max(n, 1)


@dataclass
class Slot:
    side: str            # "ally" or "enemy"
    index: int           # row 0-5
    image: QImage        # the cropped portrait, for teaching
    sig: list[float]
    slug: str | None     # hero, HIDDEN, or None when unsure


@dataclass
class Reading:
    me: str | None          # your hero (the row with the yellow badge)
    allies: list[str]       # your teammates, without you
    enemies: list[str]      # enemy heroes that are shown (never guesses the "?" ones)
    slots: list[Slot]
    me_row: int | None = None

    @property
    def found(self) -> int:
        if self.slots:
            return sum(1 for s in self.slots if s.slug not in (None, HIDDEN, EMPTY))
        return len(self.allies) + len(self.enemies) + (1 if self.me else 0)

    @property
    def unknown(self) -> int:
        return sum(1 for s in self.slots if s.slug is None)

    @property
    def hidden(self) -> int:
        return sum(1 for s in self.slots if s.slug == HIDDEN)


def read(img: QImage, layout: Layout, matcher: Matcher) -> Reading:
    me_row = None
    if layout.me_probe:
        shares = [_yellow_share(img, to_pixels(img, layout.me_probe, i * layout.row_pitch)) for i in range(6)]
        best = max(range(6), key=lambda i: shares[i])
        me_row = best if shares[best] > 0.25 else None
    slots: list[Slot] = []
    me = None
    teams = {"ally": [], "enemy": []}
    for side, rects in (("ally", layout.allies), ("enemy", layout.enemies)):
        for i, r in enumerate(rects):
            part = crop(img, r)
            sig = signature(part)
            flat = detail(part) < MIN_DETAIL
            if side == "enemy" and flat and matcher.hidden and distance(sig, matcher.hidden) <= HIDDEN_DIST:
                slug = HIDDEN  # only enemies are ever hidden, and the "?" is a flat silhouette
            elif flat:
                slug = EMPTY
            else:
                slug = matcher.match(sig, exclude=set(teams[side]))[0]
            slots.append(Slot(side, i, part, sig, slug))
            if slug in (None, HIDDEN, EMPTY):
                continue
            if side == "ally" and i == me_row:
                me = slug
            else:
                teams[side].append(slug)
    return Reading(me, teams["ally"], teams["enemy"], slots, me_row)


def badge_row(shares: list[float]) -> int | None:
    """The row with your gold badge when exactly one row has it, else None (no scoreboard)."""
    if not shares:
        return None
    best = max(range(len(shares)), key=lambda i: shares[i])
    if shares[best] < BADGE_ON or any(v > BADGE_OFF for i, v in enumerate(shares) if i != best):
        return None
    return best


def scoreboard_showing(img: QImage, layout: "Layout") -> bool:
    """Cheap check that the Tab scoreboard is on screen: the gold badge of your row is there."""
    if img.isNull() or not layout or not layout.me_probe:
        return False
    return badge_row([_yellow_share(img, to_pixels(img, layout.me_probe, i * layout.row_pitch))
                      for i in range(6)]) is not None


def grab_badges(layout: "Layout") -> QImage:
    """Only the narrow column where the gold badge sits, as a full-height picture (the rest left
    black), so the check every SCAN_MS stays cheap."""
    screen = QGuiApplication.primaryScreen()
    if not screen or not layout or not layout.me_probe:
        return QImage()
    g = screen.geometry()
    x, y, w, h = layout.me_probe
    left = round(g.width() / 2 + x * g.height())
    top = round(y * g.height())
    width = max(1, round(w * g.height()))
    height = round((h + 6 * layout.row_pitch) * g.height())
    part = screen.grabWindow(0, left, top, width, height).toImage()
    if part.isNull():
        return part
    ratio = part.height() / max(1, height)  # display scaling: grabbed pixels per logical pixel
    full = QImage(round(g.width() * ratio), round(g.height() * ratio), QImage.Format_RGB32)
    full.fill(0)
    from PySide6.QtGui import QPainter
    p = QPainter(full)
    p.drawImage(round(left * ratio), round(top * ratio), part)
    p.end()
    return full


def grab_screen() -> QImage:
    screen = QGuiApplication.primaryScreen()
    return screen.grabWindow(0).toImage() if screen else QImage()


def foreground_info() -> tuple[str, str]:
    """(window title, program file name) of the window in front. Only asks Windows for names:
    nothing inside the game is read."""
    if not sys.platform.startswith("win"):
        return "", ""
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    exe = ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION: name only
    if h:
        path = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, path, ctypes.byref(size)):
            exe = path.value.replace("/", "\\").rsplit("\\", 1)[-1]
        kernel32.CloseHandle(h)
    return buf.value, exe


OWN_EXE = ("rivalsdpspick", "python")


def is_own(title: str, exe: str) -> bool:
    return exe.lower().startswith(OWN_EXE) or title.lower().startswith("rivals dps pick")


def game_running() -> bool:
    """Is a Marvel Rivals window open (anywhere)? Looks at window titles only."""
    if not sys.platform.startswith("win"):
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if any(t in buf.value.lower() for t in GAME_TITLES):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(each, 0)
    return bool(found)


def is_game(title: str, exe: str) -> bool:
    t, e = title.lower(), exe.lower()
    return any(g in t for g in GAME_TITLES) or e.startswith("marvel")


def game_in_front() -> bool:
    return is_game(*foreground_info())


class TabWatcher(QObject):
    """Calls on_capture(image) while Tab is held in the game: once after HOLD_MS, then every REPEAT_MS."""

    def __init__(self, on_capture: Callable[[QImage], None], parent: QObject | None = None,
                 grab: Callable[[], QImage] = grab_screen, in_game: Callable[[], bool] = game_in_front,
                 layout: Callable[[], "Layout | None"] = lambda: None,
                 peek: Callable[["Layout"], QImage] = grab_badges):
        super().__init__(parent)
        self.on_capture = on_capture
        self.layout = layout
        self.peek = peek
        self.last_scan = float("-inf")
        self.board_up = False
        self.key_seen = False
        self.grab = grab
        self.in_game = in_game
        self.info = foreground_info
        self.status = "waiting for Tab (or the scoreboard on screen) in the game"
        self.down_since: float | None = None
        self.pending = False
        self.combo = False
        self.last_shot = float("-inf")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self._state = None
        if sys.platform.startswith("win"):
            import ctypes
            self._state = ctypes.windll.user32.GetAsyncKeyState

    def start(self):
        if self._state or self.peek is not grab_badges:
            self.timer.start(POLL_MS)

    def stop(self):
        self.timer.stop()
        self.down_since = None

    def _poll(self, now: float | None = None):
        """A tap or a hold both count: the shot is taken HOLD_MS after Tab went down (the scoreboard
        needs a moment to appear), then every REPEAT_MS while Tab stays held."""
        now = time.monotonic() if now is None else now
        state = self._state(VK_TAB) if self._state else 0
        pressed = bool(state & 0x8000)
        tapped = bool(state & 1)  # went down since the last check, even if already released
        if not (pressed or tapped) and self.down_since is None:
            self._scan(now)
            return
        if (pressed or tapped) and self.down_since is None:
            self.key_seen = True
            self.down_since = now
            # Alt+Tab etc. switch windows: only a press made while the game is in front counts, and the
            # game must still be in front when the shot is taken (checked in _shoot). Held keys like
            # Ctrl (crouch) don't matter.
            self.combo = not self.in_game()
            self.pending = not self.combo
            if self.combo:
                title, exe = self.info()
                self.status = (time.strftime("%H:%M:%S") + "  Tab pressed outside the game"
                               + ("  (this app had focus)" if is_own(title, exe) else ""))
            else:
                self.status = time.strftime("%H:%M:%S") + "  Tab pressed"
        if self.combo:
            if not pressed:
                self.down_since = None
                self.combo = False
            return
        if self.down_since is None:
            return
        held = (now - self.down_since) * 1000
        due = self.pending and held >= HOLD_MS
        again = pressed and held >= HOLD_MS and (now - self.last_shot) * 1000 >= REPEAT_MS
        if due or again:
            self.pending = False
            self.last_shot = now
            self._shoot()
        if not pressed and not self.pending:
            self.down_since = None

    def _scan(self, now: float):
        """Fallback for when Windows doesn't let the app see the Tab key while the game is in front:
        look at the screen itself. When the scoreboard (your gold badge) appears, read it at once,
        then every REPEAT_MS while it stays up."""
        if (now - self.last_scan) * 1000 < SCAN_MS:
            return
        self.last_scan = now
        layout = self.layout()
        if layout is None or not self.in_game():
            self.board_up = False
            return
        up = scoreboard_showing(self.peek(layout), layout)
        if up and (not self.board_up or (now - self.last_shot) * 1000 >= REPEAT_MS):
            self.last_shot = now
            self.status = time.strftime("%H:%M:%S") + "  scoreboard seen on screen: read"
            self.on_capture(self.grab())
        self.board_up = up

    def _modifier_held(self) -> bool:
        if not self._state:
            return False
        return any(self._state(vk) & 0x8000 for vk in MODIFIER_VKS)

    def _shoot(self):
        if self.in_game():
            self.status = time.strftime("%H:%M:%S") + "  Tab in the game: screenshot taken"
            self.on_capture(self.grab())
            return
        title, exe = self.info()
        if is_own(title, exe):
            self.status = (time.strftime("%H:%M:%S") + "  Tab went to this app, not the game: click into "
                           "the game (or press Esc here) and press Tab again")
        else:
            self.status = (time.strftime("%H:%M:%S") + f"  Tab pressed, but the window in front isn't the game: "
                           f"\"{title or '?'}\" ({exe or '?'})")

    def feed(self, pressed: bool, now: float, alt: bool = False):
        """Drive the watcher by hand (tests)."""
        self._state = lambda vk: 0x8000 if (pressed if vk == VK_TAB else alt and vk == 0x12) else 0
        self._poll(now)

    def tick(self, now: float):
        """Drive the screen scan by hand, with no key down (tests)."""
        self._state = lambda vk: 0
        self._poll(now)


def save_capture(folder: Path, img: QImage, keep: int = 5) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("tab-%Y%m%d-%H%M%S.png")
    img.save(str(path))
    for old in sorted(folder.glob("tab-*.png"))[:-keep]:
        old.unlink(missing_ok=True)
    return path


ICONS_PAGE = "https://rivalskins.com/assets/lord-icons/"
AVATAR_RE = re.compile(r"https://rivalskins\.com/wp-content/uploads/marvel-assets/ui/heroes/avatar/"
                       r"([a-z0-9-]+)_avatar\.png")
LORD_RE = re.compile(r"https://rivalskins\.com/wp-content/uploads/marvel-assets/assets/lord-icons/"
                     r"([A-Za-z0-9%&#;. -]+?)(?:%20| )Deluxe(?:%20| )Avatar\.png")


def download_avatars(folder: Path, get: Callable[[str], bytes] | None = None) -> tuple[int, int]:
    """Save the in-game hero avatars listed on rivalskins.com (the art the Tab scoreboard uses) into
    `folder`, once, for this computer only. Returns (new files, files already there)."""
    import urllib.request
    from .scraper import USER_AGENT

    def fetch(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()

    get = get or fetch
    page = get(ICONS_PAGE).decode("utf-8", errors="replace")
    folder.mkdir(parents=True, exist_ok=True)
    new = have = 0
    import html as _html
    from urllib.parse import unquote
    found = {m.group(0): f"{m.group(1)}_avatar" for m in AVATAR_RE.finditer(page)}
    for m in LORD_RE.finditer(page):
        name = unquote(_html.unescape(m.group(1))).replace("&", "and").replace("/", " ").strip()
        found[_html.unescape(m.group(0))] = f"{name}-Lord"
    urls = sorted(found.items(), key=lambda kv: kv[1])
    for url, name in urls:
        target = folder / f"{name}.png"
        if target.exists():
            have += 1
            continue
        data = get(url)
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            target.write_bytes(data)
            new += 1
        time.sleep(0.1)  # be gentle with a fan site
    return new, have
