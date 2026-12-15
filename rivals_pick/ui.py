"""Desktop window (PySide6): Ban -> Your team -> Enemy team, then pick suggestions.

Everything is entered by hand. The app never reads the game's memory,
network traffic or screen, so it can't trip anti-cheat.
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QDialog, QInputDialog, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSystemTrayIcon, QToolButton, QVBoxLayout,
                               QWidget)

from .settings_panel import SettingsPanel
from . import __version__, data_store, engine, history, hotkey, ocr, portraits, profile, scoreboard, scraper, updater, winfocus

STEPS = [  # key, title, color, max heroes
    ("ban", "Bans", "#ff4d5e", 6),  # 3 per team
    ("ally", "Your team", "#3d8bfd", 5),
    ("enemy", "Enemy team", "#ff9f1c", 6),
]
STEP = {k: (t, c, n) for k, t, c, n in STEPS}
NEXT_STEP = {"ban": "ally", "ally": "enemy"}  # auto-advance when a step is full
ROLE_COLORS = {"vanguard": "#4c7dff", "duelist": "#ff5c6c", "strategist": "#2ecc9a"}
ROLE_TITLES = {"vanguard": "Vanguard", "duelist": "Duelist", "strategist": "Strategist"}
TIER_COLORS = {"S+": "#ff9f1c", "S": "#ffd23f", "A": "#7bd389", "B": "#4cc9f0", "C": "#a0a4ab", "D": "#6c7078"}
FOOT = ("{key} show/hide  ·  right-click a hero to ★ it  ·  manual input only, never reads the game  ·  "
        "data: rivalsdata.com  ·  not affiliated with NetEase or Marvel")
TILE = 50
GRID_COLS = 10

QSS = """
* { font-family: 'Segoe UI', 'Inter', sans-serif; color: #e6e8eb; font-size: 12px; }
QMainWindow, #root { background: #0d0f13; }
#card { background: #15181e; border: 1px solid #21252d; border-radius: 12px; }
#title { font-size: 16px; font-weight: 700; }
#muted { color: #8a8f98; }
#foot { color: #5d626b; font-size: 10px; }
#dot { font-size: 14px; }
#teamrow { background: #1a1d24; border: 1px solid #22262e; border-radius: 10px; }
QLineEdit { background: #1d2128; border: 1px solid #2a2f38; border-radius: 8px; padding: 7px 10px; }
QLineEdit:focus { border-color: #ff7a45; }
QPushButton { background: #22262f; border: 1px solid #2c313b; border-radius: 8px; padding: 5px 11px; }
QPushButton:hover { background: #2a2f3a; }
QPushButton#ghost { background: transparent; border: 1px solid #2c313b; }
QPushButton#ghost:hover { background: #1d2128; }
QPushButton#accent { background: #ff7a45; color: #0d0f13; border: none; font-weight: 700; }
QPushButton#chip { border-radius: 13px; padding: 3px 10px; }
QPushButton#win { background: #15301f; border-color: #1f6b3e; color: #7be3a6; font-weight: 600; }
QPushButton#loss { background: #33171b; border-color: #6b2630; color: #ff8a95; font-weight: 600; }
QPushButton#chip:checked { background: #e6e8eb; color: #0d0f13; border-color: #e6e8eb; font-weight: 600; }
QPushButton#hint { background: #2a2412; border: 1px solid #6b5a1e; color: #ffd23f; text-align: left;
                   padding: 6px 10px; border-radius: 8px; }
QPushButton#gear { background: transparent; border: 1px solid #2c313b; border-radius: 8px; padding: 3px 9px;
                   font-size: 15px; }
QPushButton#gear:hover { background: #1d2128; }
QToolButton#hero { background: transparent; border: none; border-radius: 8px; padding: 1px; }
QToolButton#hero:hover { background: #232832; }
QMenu { background: #1a1d24; border: 1px solid #2c313b; padding: 4px; }
QMenu::item { padding: 6px 18px 6px 24px; border-radius: 6px; }
QMenu::item:selected { background: #2a2f3a; }
QMenu::item:disabled { color: #5d626b; }
QSlider::groove:horizontal { height: 4px; background: #2a2f38; border-radius: 2px; }
QSlider::handle:horizontal { background: #e6e8eb; width: 14px; margin: -6px 0; border-radius: 7px; }
QScrollArea, QScrollArea > QWidget > QWidget { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #2a2f38; border-radius: 4px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QToolTip { background: #22262f; color: #e6e8eb; border: 1px solid #2c313b; }
"""


def initials_tile(hero: dict, size: int) -> QPixmap:
    """Fallback tile when no portrait is available: role color + initials."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    base = QColor(ROLE_COLORS[hero["role"]])
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, base.darker(130))
    g.setColorAt(1, base.darker(260))
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, size * 0.18, size * 0.18)
    p.fillPath(path, g)
    words = [w for w in hero["name"].replace("(", "").replace(")", "").split() if w[0].isalpha()]
    text = "".join(w[0] for w in words[:2]).upper() if len(words) > 1 else words[0][:2].capitalize()
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * 0.36))
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(pm.rect(), Qt.AlignCenter, text)
    p.end()
    return pm


def rounded(img: QPixmap, size: int) -> QPixmap:
    src = img.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, size * 0.18, size * 0.18)
    p.setClipPath(path)
    p.drawPixmap((size - src.width()) // 2, (size - src.height()) // 2, src)
    p.end()
    return pm


def draw_star(p: QPainter, size: int):
    """Small gold star badge in the top-right corner: hero is in your pool."""
    import math
    r = size * 0.15
    cx, cy = size - r - 3, r + 3
    p.setBrush(QColor(15, 17, 21, 200))
    p.setPen(Qt.NoPen)
    p.drawEllipse(int(cx - r - 2), int(cy - r - 2), int(2 * r + 4), int(2 * r + 4))
    path = QPainterPath()
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        a = -math.pi / 2 + i * math.pi / 5
        x, y = cx + rad * math.cos(a), cy + rad * math.sin(a)
        path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
    path.closeSubpath()
    p.fillPath(path, QColor("#ffd23f"))


def decorate(base: QPixmap, state: str | None, star: bool = False) -> QPixmap:
    """Overlay the selection state: colored ring for picks, dimmed + cross for bans."""
    if not state and not star:
        return base
    size = base.width()
    pm = QPixmap(base)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if state == "ban":
        path = QPainterPath()
        path.addRoundedRect(0, 0, size, size, size * 0.18, size * 0.18)
        p.fillPath(path, QColor(15, 17, 21, 175))
        p.setPen(QPen(QColor(STEP["ban"][1]), max(3, size // 16), Qt.SolidLine, Qt.RoundCap))
        m = size * 0.28
        p.drawLine(int(m), int(m), int(size - m), int(size - m))
        p.drawLine(int(size - m), int(m), int(m), int(size - m))
    elif state:
        p.setPen(QPen(QColor(STEP[state][1]), 4))
        p.drawRoundedRect(2, 2, size - 4, size - 4, size * 0.18, size * 0.18)
    if star:
        draw_star(p, size)
    p.end()
    return pm


def with_badge(base: QPixmap, badge: QPixmap) -> QPixmap:
    """An enemy portrait with its best counter as a small round badge in the bottom-right corner."""
    size = base.width()
    b = max(10, size // 2)
    pm = QPixmap(base)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    x = y = size - b
    p.setBrush(QColor("#2ecc9a"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(x - 1, y - 1, b + 2, b + 2)
    clip = QPainterPath()
    clip.addEllipse(x + 1, y + 1, b - 2, b - 2)
    p.setClipPath(clip)
    p.drawPixmap(x + 1, y + 1, badge.scaled(b - 2, b - 2, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
    p.end()
    return pm


class Bus(QObject):
    portrait_ready = Signal(str, str)  # slug, path
    meta_ready = Signal(dict, str)
    profile_ready = Signal(dict, str)
    update_ready = Signal(object)
    icons_ready = Signal(str)
    names_ready = Signal(object)


class HeroButton(QToolButton):
    right_clicked = Signal(str)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.right_clicked.emit(self.hero["slug"])
            return
        super().mousePressEvent(e)

    def __init__(self, hero: dict):
        super().__init__()
        self.hero = hero
        self.setObjectName("hero")
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.setIconSize(QSize(TILE, TILE))
        self.setFixedSize(TILE + 4, TILE + 4)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{hero['name']} · {ROLE_TITLES[hero['role']]}\nRight-click: add to / remove from your hero pool")


class TeamRow(QFrame):
    """One draft row (Bans / Your team / Enemy team): click the label area to make it the active step."""
    clicked = Signal(str)

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.setObjectName("teamrow")
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)
        self.label = QLabel()
        self.label.setFixedWidth(92)
        lay.addWidget(self.label)
        self.slots = QHBoxLayout()
        self.slots.setSpacing(4)
        self.slots.setAlignment(Qt.AlignLeft)
        lay.addLayout(self.slots, 1)

    def mousePressEvent(self, e):
        self.clicked.emit(self.key)
        super().mousePressEvent(e)


SLOT = 42
TILE_SMALL = 50


class MiniOverlay(QWidget):
    """Small always-on-top strip: bans, enemy team and your team (filled by Tab), plus the top 3 picks.
    It never takes the keyboard from the game. Drag it anywhere; double-click opens the app."""
    open_main = Signal()
    moved = Signal(int, int)
    menu_requested = Signal(QPoint)
    ICON = 26
    BOX_QSS = "#mini{background:rgba(13,15,19,225);border:%s;border-radius:12px;}"

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowOpacity(0.93)
        self._drag: QPoint | None = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.box = QFrame(objectName="mini")
        self.box.setStyleSheet(self.BOX_QSS % "1px solid #2c313b")
        outer.addWidget(self.box)
        main = QHBoxLayout(self.box)
        main.setContentsMargins(8, 6, 10, 6)
        main.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.teams = QGridLayout()
        self.teams.setHorizontalSpacing(3)
        self.teams.setVerticalSpacing(3)
        left.addLayout(self.teams)
        self.alert = QLabel()
        self.alert.setStyleSheet("color:#ffb020;font-size:10px;font-weight:700;")
        self.alert.setMaximumWidth(300)
        self.alert.setWordWrap(True)
        self.alert.hide()
        left.addWidget(self.alert)
        self.info = QLabel()
        self.info.setStyleSheet("color:#b9bec7;font-size:9px;")
        self.info.setMaximumWidth(300)
        self.info.setWordWrap(True)
        self.info.hide()
        left.addWidget(self.info)
        self.status = QLabel()
        self.status.setStyleSheet("color:#8a8f98;font-size:9px;")
        self.status.setMaximumWidth(240)
        self.status.setWordWrap(True)
        left.addWidget(self.status)
        main.addLayout(left)
        self.row = QVBoxLayout()
        self.row.setSpacing(2)
        main.addLayout(self.row)
        self.setToolTip("Updates every time you press Tab in a match. Drag to move, double-click to open the app, "
                        "right-click for map, Won / Lost and new match.")
        self.setCursor(Qt.SizeAllCursor)
        self._flash = QTimer(self, interval=250, timeout=self._blink)
        self._flash_n = 0
        self._alert_off = QTimer(self, singleShot=True, timeout=self.alert.hide)

    def set_info(self, text: str):
        self.info.setText(text)
        self.info.setVisible(bool(text))
        self.adjustSize()

    def show_alert(self, text: str, seconds: int = 15):
        """Orange line under the teams plus a few seconds of a blinking border."""
        self.alert.setText(text)
        self.alert.show()
        self.adjustSize()
        self._flash_n = 12
        self._flash.start()
        self._alert_off.start(seconds * 1000)

    def _blink(self):
        self._flash_n -= 1
        on = self._flash_n % 2 == 1
        self.box.setStyleSheet(self.BOX_QSS % ("2px solid #ffb020" if on else "1px solid #2c313b"))
        if self._flash_n <= 0:
            self._flash.stop()
            self.box.setStyleSheet(self.BOX_QSS % "1px solid #2c313b")

    def contextMenuEvent(self, e):
        self.menu_requested.emit(e.globalPos())

    def set_teams(self, rows: list[tuple[str, str, list[QPixmap], int]], tips: list[list[str]] | None = None):
        """rows: (label, color, portraits, slots) for bans, enemy team, your team; tips: text per portrait."""
        while self.teams.count():
            w = self.teams.takeAt(0).widget()
            if w:
                w.deleteLater()
        for r, (label, color, pics, n) in enumerate(rows):
            t = QLabel(f"<span style='color:{color};font-weight:700;font-size:10px'>{label}</span>")
            t.setFixedWidth(44)
            self.teams.addWidget(t, r, 0)
            for i in range(n):
                cell = QLabel()
                cell.setFixedSize(self.ICON, self.ICON)
                if i < len(pics):
                    cell.setPixmap(pics[i])
                    if tips and i < len(tips[r]):
                        cell.setToolTip(tips[r][i])
                else:
                    cell.setStyleSheet("background:#1d2128;border-radius:5px;")
                self.teams.addWidget(cell, r, i + 1)
        self.adjustSize()

    def set_picks(self, items: list[tuple[QPixmap, str, str, str, bool]], title: str):
        while self.row.count():
            item = self.row.takeAt(0)
            w = item.widget() or (item.layout() and None)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                lay = item.layout()
                while lay.count():
                    x = lay.takeAt(0).widget()
                    if x:
                        x.deleteLater()
        self.row.addWidget(QLabel(f"<span style='color:#ff7a45;font-weight:700;font-size:10px'>BEST {title}</span>"))
        if not items:
            self.row.addWidget(QLabel("<span style='color:#8a8f98'>no picks</span>"))
        for pm, name, tier, color, new in items:
            line = QHBoxLayout()
            line.setSpacing(5)
            img = QLabel()
            img.setPixmap(pm.scaled(22, 22, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            line.addWidget(img)
            badge = " <span style='color:#2ecc9a;font-size:9px'>NEW</span>" if new else ""
            line.addWidget(QLabel(f"<span style='background:{color};color:#0d0f13;font-weight:700;font-size:10px'>"
                                  f"&nbsp;{tier}&nbsp;</span> <b style='font-size:11px'>{name}</b>{badge}"))
            line.addStretch(1)
            self.row.addLayout(line)
        self.adjustSize()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.moved.emit(self.x(), self.y())

    def mouseDoubleClickEvent(self, e):
        self.open_main.emit()


class Window(QMainWindow):
    def __init__(self, fetch_portraits: bool = True):
        super().__init__()
        self.setWindowTitle(f"Rivals DPS Pick {__version__}")
        self.setWindowIcon(QIcon(str(data_store.PACKAGE_DATA / "logo.png")))
        self.dir = data_store.user_dir()
        self.pdir = portraits.portrait_dir(self.dir)
        self.heroes = sorted(data_store.load_heroes(self.dir), key=lambda h: h["name"])
        self.by_slug = {h["slug"]: h for h in self.heroes}
        self.teamups = data_store.load_teamups(self.heroes, self.dir)
        self.maps = data_store.load_maps(self.dir)
        self.mode_key: str | None = None    # convoy / domination / convergence, picked per match
        self.map_name: str | None = None
        self.counters: dict[str, tuple[str, list[str]]] = {}  # enemy slug -> (best answer, reasons)
        self._swap_alert: str | None = None  # set when an enemy swap is seen, shown once picks are ranked
        self.result_saved = False
        self.snapshot = data_store.load_snapshot()
        self.meta = self.snapshot
        self.picks: dict[str, list[str]] = {k: [] for k, *_ in STEPS}
        self.step = "ban"
        self.selected: tuple[str, int] | None = None  # slot picked for a quick swap
        self.role_filter = "all"
        self.suggest_role = "duelist"
        self.images: dict[str, QPixmap] = {}
        self.update_info = None
        self.history = history.History(self.dir / "history.jsonl")
        self.played: str | None = None       # the hero you said you played this match
        self.changes: list[tuple[float, str]] = []  # recent team changes, newest last
        self.prev_top: list[str] = []
        self._mark_new = False
        self.bus = Bus()
        self.bus.portrait_ready.connect(self._portrait_ready)
        self.bus.meta_ready.connect(self._meta_ready)
        self.bus.profile_ready.connect(self._profile_ready)
        self.bus.update_ready.connect(self._update_ready)
        self.settings = profile.Settings(self.dir / "settings.json")
        self.hotkey_name = self.settings.data.get("hotkey", hotkey.DEFAULT_KEY)
        if self.hotkey_name not in hotkey.VK:
            self.hotkey_name = hotkey.DEFAULT_KEY
        self.hotkey = None  # set by main()
        self.pool = ThreadPoolExecutor(max_workers=4)
        for h in self.heroes:
            local = portraits.local_portrait(self.pdir, h["slug"])
            if local:
                self._load_image(h["slug"], str(local))
        self._build()
        self.tab_watcher = scoreboard.TabWatcher(self.on_scoreboard, self, layout=lambda: self.scoreboard_layout())
        self._matcher: scoreboard.Matcher | None = None
        self.settings_panel = SettingsPanel(self, self.centralWidget())
        self.tab_rows = {"ally": [None] * 6, "enemy": [None] * 6}
        self.bus.icons_ready.connect(self.settings_panel.icons_downloaded)
        self.bus.names_ready.connect(self._names_ready)
        self.set_tab_read(self.settings.data.get("tab_read", False), save=False)
        self._tab_timer = QTimer(self, interval=500, timeout=self._draw_tab_status)
        self._tab_timer.start()
        self._draw_tab_status()
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.new_match)
        self.refresh_meta(force=False)
        # while the app runs, look for fresh meta every hour (the download itself happens at most every
        # scraper.MAX_AGE, so a new patch shows up the same day)
        self._meta_timer = QTimer(self, interval=60 * 60 * 1000, timeout=lambda: self.refresh_meta(force=False))
        self._meta_timer.start()
        self._show_profile(self.settings.data.get("profile"))
        if self.settings.data.get("uid"):
            self.refresh_profile()
        if fetch_portraits:
            self._fetch_missing_portraits()
            self.check_updates(silent=True)
        self.redraw()
        self._set_mini(self.mini_action.isChecked(), save=False)

    # ---------- images ----------
    def _load_image(self, slug: str, path: str) -> bool:
        img = QImage(path)
        if img.isNull():
            return False
        self.images[slug] = QPixmap.fromImage(img)
        return True

    def pix(self, slug: str, size: int) -> QPixmap:
        if slug in self.images:
            return rounded(self.images[slug], size)
        return initials_tile(self.by_slug[slug], size)

    def _fetch_missing_portraits(self):
        for h in self.heroes:
            if h["slug"] in self.images:
                continue

            def job(h=h):
                try:
                    path = portraits.download_portrait(self.pdir, h["slug"], h.get("wiki_name", h["name"]))
                except Exception:
                    path = None
                if path:
                    self.bus.portrait_ready.emit(h["slug"], str(path))

            self.pool.submit(job)

    def _portrait_ready(self, slug: str, path: str):
        if self._load_image(slug, path):
            self.redraw()

    # ---------- layout ----------
    def _build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 10, 12, 8)
        outer.setSpacing(8)

        # header: logo, title, status dot, profile, new match, menu
        head = QHBoxLayout()
        head.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(data_store.PACKAGE_DATA / "logo.png")).scaled(
            26, 26, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        head.addWidget(logo)
        head.addWidget(QLabel("Rivals DPS Pick", objectName="title"))
        self.status = QLabel("●", objectName="dot")
        self.status.setToolTip("Loading meta…")
        head.addWidget(self.status)
        head.addStretch()
        self.update_btn = QPushButton("⬆ Update", objectName="accent")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.clicked.connect(self.install_update)
        self.update_btn.hide()
        head.addWidget(self.update_btn)
        self.profile_btn = QPushButton("Link profile", objectName="ghost")
        self.profile_btn.setCursor(Qt.PointingHandCursor)
        self.profile_btn.clicked.connect(self.ask_profile)
        head.addWidget(self.profile_btn)
        b = QPushButton("New match", objectName="ghost")
        b.setToolTip("Clear everything (Ctrl+R)")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.new_match)
        head.addWidget(b)

        self.overlay = QAction("Overlay on top of the game", self, checkable=True)
        self.overlay.setChecked(self.settings.data.get("overlay", True))
        self.overlay.toggled.connect(self._on_top)
        self.compact = QAction("Compact (hide hero grid)", self, checkable=True)
        self.compact.setChecked(self.settings.data.get("compact", False))
        self.compact.toggled.connect(self._set_compact)
        self.mini_action = QAction("Top overlay: bans, both teams and top 3 picks", self, checkable=True)
        self.mini_action.setChecked(self.settings.data.get("mini", False))
        self.mini_action.toggled.connect(self._set_mini)
        self.only_pool = QAction("Only suggest my ★ heroes", self, checkable=True)
        self.only_pool.toggled.connect(lambda _on: self.update_results())
        menu_btn = QPushButton("⚙", objectName="gear")
        menu_btn.setToolTip("Settings")
        menu_btn.setCursor(Qt.PointingHandCursor)
        menu_btn.clicked.connect(lambda: self.open_settings())
        head.addWidget(menu_btn)
        outer.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(10)
        outer.addLayout(body, 1)

        # ---- left: draft
        left = QFrame(objectName="card")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)
        self.team_rows: dict[str, TeamRow] = {}
        self.slot_rows: dict[str, QHBoxLayout] = {}
        for key, *_ in STEPS:
            tr = TeamRow(key)
            tr.clicked.connect(self.set_step)
            self.team_rows[key] = tr
            self.slot_rows[key] = tr.slots
            ll.addWidget(tr)

        sb = QHBoxLayout()
        sb.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Type a hero + Enter   ·   1–6 swap enemy   ·   Ctrl+1–5 swap yours")
        self.search.textChanged.connect(lambda _t: self._on_search())
        self.search.installEventFilter(self)
        sb.addWidget(self.search, 1)
        group = QButtonGroup(self)
        self.filter_chips: list[QPushButton] = []
        for key, label, tip in (("all", "All", "All heroes"), ("vanguard", "T", "Vanguards"),
                                ("duelist", "D", "Duelists"), ("strategist", "S", "Strategists")):
            c = QPushButton(label, objectName="chip", checkable=True, checked=key == "all")
            c.setToolTip(tip)
            c.setFixedWidth(40 if key == "all" else 30)
            c.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            group.addButton(c)
            sb.addWidget(c)
            self.filter_chips.append(c)
        ll.addLayout(sb)

        self.hint = QLabel(objectName="muted", wordWrap=True)
        ll.addWidget(self.hint)
        self.tab_label = QLabel(objectName="muted", wordWrap=True)
        self.tab_label.setCursor(Qt.PointingHandCursor)
        self.tab_label.mousePressEvent = lambda _e: self.open_settings("Tab scoreboard")
        ll.addWidget(self.tab_label)
        self.match_box = QWidget()
        mb = QHBoxLayout(self.match_box)
        mb.setContentsMargins(0, 0, 0, 0)
        self.match_row = QHBoxLayout()
        self.match_row.setSpacing(4)
        mb.addLayout(self.match_row)
        mb.addStretch()
        self.match_box.hide()
        ll.addWidget(self.match_box)

        self.ban_box = QWidget()
        bb = QHBoxLayout(self.ban_box)
        bb.setContentsMargins(0, 0, 0, 0)
        bb.setSpacing(4)
        lab = QLabel("<span style='color:#ff4d5e;font-weight:600'>Most banned</span>")
        lab.setFixedWidth(92)
        bb.addWidget(lab)
        self.ban_row = QHBoxLayout()
        self.ban_row.setSpacing(2)
        bb.addLayout(self.ban_row)
        bb.addStretch()
        ll.addWidget(self.ban_box)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setSpacing(2)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(holder)
        ll.addWidget(self.scroll, 1)
        self.compact_spacer = QLabel(
            "<div style='color:#8a8f98;line-height:150%'>"
            "<b>1–6</b> pick an enemy slot, type the new hero, <b>Enter</b><br>"
            "<b>Ctrl+1–5</b> same for your team  ·  <b>Esc</b> back to the game<br>"
            "Short names: <i>sl</i> Star-Lord, <i>ws</i> Winter Soldier, <i>cnd</i> Cloak & Dagger</div>")
        self.compact_spacer.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.compact_spacer.setWordWrap(True)
        ll.addWidget(self.compact_spacer, 1)
        self.grid_card = left
        body.addWidget(left, 1)

        self.hero_buttons: dict[str, HeroButton] = {}
        for h in self.heroes:
            hb = HeroButton(h)
            hb.clicked.connect(lambda _=False, s=h["slug"]: self.toggle(s))
            hb.right_clicked.connect(self.toggle_pool)
            self.hero_buttons[h["slug"]] = hb

        # ---- right: picks
        res = QFrame(objectName="card")
        res.setFixedWidth(370)
        rl = QVBoxLayout(res)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(6)
        rh = QHBoxLayout()
        rh.addWidget(QLabel("<span style='font-size:15px;font-weight:700'>Best picks</span>"))
        rh.addStretch()
        rg = QButtonGroup(self)
        self.role_chips: dict[str, QPushButton] = {}
        for key, label in (("duelist", "DPS"), ("vanguard", "Tank"), ("strategist", "Support")):
            c = QPushButton(label, objectName="chip", checkable=True, checked=key == "duelist")
            self.role_chips[key] = c
            c.clicked.connect(lambda _=False, k=key: self._set_suggest_role(k))
            rg.addButton(c)
            rh.addWidget(c)
        rl.addLayout(rh)
        mr = QHBoxLayout()
        self.map_btn = QPushButton(objectName="ghost")
        self.map_btn.setCursor(Qt.PointingHandCursor)
        self.map_btn.setToolTip("Map or mode of this match: picks get a small nudge for it")
        self.map_btn.clicked.connect(lambda: self.map_menu().exec(
            self.map_btn.mapToGlobal(QPoint(0, self.map_btn.height()))))
        mr.addWidget(self.map_btn)
        self.teamup_label = QLabel(objectName="muted", wordWrap=True)
        self.teamup_label.setTextFormat(Qt.RichText)
        mr.addWidget(self.teamup_label, 1)
        rl.addLayout(mr)
        self.comp = QLabel(objectName="muted", wordWrap=True)
        rl.addWidget(self.comp)
        self.role_hint = QPushButton(objectName="hint")
        self.role_hint.setCursor(Qt.PointingHandCursor)
        self.role_hint.clicked.connect(self._take_hint)
        self.role_hint.hide()
        rl.addWidget(self.role_hint)
        self.recent = QLabel(objectName="muted")
        self.recent.setTextFormat(Qt.RichText)
        self.recent.hide()
        rl.addWidget(self.recent)
        self.results = QVBoxLayout()
        self.results.setSpacing(6)
        rl.addLayout(self.results)
        rl.addStretch()
        rr = QHBoxLayout()
        self.played_label = QLabel(objectName="muted")
        rr.addWidget(self.played_label, 1)
        for text, won in (("Won", True), ("Lost", False)):
            b = QPushButton(text, objectName="win" if won else "loss")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Save this match to your stats and start a new one")
            b.clicked.connect(lambda _=False, won=won: self.record_result(won))
            rr.addWidget(b)
        rl.addLayout(rr)
        sl = QHBoxLayout()
        sl.addWidget(QLabel("Meta", objectName="muted"))
        self.slider = QSlider(Qt.Horizontal, minimum=0, maximum=30, value=15)
        self.slider.setToolTip("How much counters matter compared with the meta")
        self.slider.valueChanged.connect(lambda _v: self.update_results())
        sl.addWidget(self.slider)
        sl.addWidget(QLabel("Counters", objectName="muted"))
        rl.addLayout(sl)
        body.addWidget(res)

        self.foot = foot = QLabel(FOOT.format(key=self.hotkey_name), objectName="foot")
        outer.addWidget(foot)
        self._layout_grid()
        self._set_compact(self.compact.isChecked(), save=False)
        self.mini = MiniOverlay()
        self.mini.open_main.connect(lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        self.mini.moved.connect(self._mini_moved)
        self.mini.menu_requested.connect(self._mini_menu)
        pos = self.settings.data.get("mini_pos")
        if pos:
            self.mini.move(*pos)
        self._recent_timer = QTimer(self)
        self._recent_timer.timeout.connect(self._draw_recent)
        self._recent_timer.start(5000)

    def _layout_grid(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if isinstance(w, HeroButton):
                w.setParent(None)
            elif w:
                w.deleteLater()
        q = self.search.text().strip().lower()
        row = 0
        roles = ["vanguard", "duelist", "strategist"] if self.role_filter == "all" else [self.role_filter]
        cols = GRID_COLS
        for role in roles:
            members = [h for h in self.heroes if h["role"] == role and (not q or q in h["name"].lower())]
            if not members:
                continue
            header = QLabel(f"<span style='color:{ROLE_COLORS[role]};font-weight:700;font-size:11px;"
                            f"letter-spacing:1px'>{ROLE_TITLES[role].upper()}</span>")
            header.setContentsMargins(2, 4 if row else 0, 0, 0)
            self.grid.addWidget(header, row, 0, 1, cols)
            row += 1
            for i, h in enumerate(members):
                hb = self.hero_buttons[h["slug"]]
                self.grid.addWidget(hb, row + i // cols, i % cols)
                hb.show()
            row += (len(members) + cols - 1) // cols

    # ---------- state ----------
    def _set_filter(self, key: str):
        self.role_filter = key
        self._layout_grid()

    def _set_suggest_role(self, key: str):
        self.suggest_role = key
        self.prev_top = []
        self.update_results()

    def _on_top(self, on: bool, show: bool = True):
        self.settings.data["overlay"] = on
        self.settings.save()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.setWindowOpacity(0.95 if on else 1.0)
        if show:
            self.show()
        self._apply_no_activate()

    def _apply_no_activate(self):
        """Overlay mode: clicks work, but the game keeps the keyboard (so Tab reaches it)."""
        winfocus.set_no_activate(int(self.winId()), self.overlay.isChecked())

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_no_activate()

    def _typing_done(self):
        if self.overlay.isChecked():
            winfocus.give_back(int(self.winId()))

    # ---------- keyboard ----------
    def _on_search(self):
        self._layout_grid()
        self._draw_matches()

    def _draw_matches(self):
        while self.match_row.count():
            w = self.match_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        found = self._typed_matches()[:6]
        self.match_box.setVisible(bool(found))
        for i, h in enumerate(found):
            b = QToolButton()
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setIconSize(QSize(28, 28))
            b.setIcon(QIcon(self.pix(h["slug"], 28)))
            b.setText(h["name"] + ("  ⏎" if i == 0 else ""))
            b.setStyleSheet("QToolButton{background:%s;border:none;border-radius:8px;padding:2px 8px 2px 2px;}"
                            % ("#2b313c" if i == 0 else "transparent"))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=h["slug"]: self._pick_typed(s))
            self.match_row.addWidget(b)

    def _typed_matches(self) -> list[dict]:
        """Typed matches for the row being filled; banned heroes are left out for the teams."""
        target = self.selected[0] if self.selected else self.step
        banned = set(self.picks["ban"]) if target != "ban" else set()
        return [h for h in engine.match_heroes(self.heroes, self.search.text()) if h["slug"] not in banned]

    def _pick_typed(self, slug: str):
        self.search.clear()
        self.toggle(slug)
        self.search.setFocus()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.MouseButtonPress and self.overlay.isChecked():
            winfocus.take_keyboard(int(self.winId()))  # typing: borrow the keyboard from the game
        if obj is self.search and event.type() == QEvent.KeyPress and self.handle_key(event.key(), event.modifiers()):
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, e):
        if not self.handle_key(e.key(), e.modifiers()):
            if e.text() and e.text().isprintable():
                self.search.setFocus()
                self.search.insert(e.text())
                return
            super().keyPressEvent(e)

    def handle_key(self, key: int, mods) -> bool:
        """Shortcuts: digits pick a slot for a swap, Enter adds the top match, Esc backs out."""
        if Qt.Key_1 <= key <= Qt.Key_6:
            n = key - Qt.Key_1
            team = "ally" if mods & Qt.ControlModifier else "enemy"
            if team == "ally" and n > 4:
                return True
            if n < len(self.picks[team]):
                self.selected = (team, n)
            else:
                self.selected = None
                self.step = team
            self.redraw()
            self.search.setFocus()
            return True
        if key in (Qt.Key_Return, Qt.Key_Enter):
            found = self._typed_matches()
            if found:
                self._pick_typed(found[0]["slug"])
            if not self.selected and not self.search.text():
                self._typing_done()
            return True
        if key == Qt.Key_Tab and self.settings.data.get("tab_read") and scoreboard.game_running():
            # Tab pressed while this app has focus: step aside so the game gets the next Tab.
            self.hide()
            return True
        if key == Qt.Key_Escape:
            if self.search.text():
                self.search.clear()
            elif self.selected:
                self.selected = None
                self.redraw()
            elif self.overlay.isChecked():
                self._typing_done()  # overlay stays visible, keyboard goes back to the game
            else:
                self.hide()
            return True
        return False

    def _set_compact(self, on: bool, save: bool = True):
        if save:
            self.settings.data["compact"] = on
            self.settings.save()
        self.scroll.setVisible(not on)
        self.compact_spacer.setVisible(on)
        for c in self.filter_chips:
            c.setVisible(not on)
        self.resize(*((900, 470) if on else (1010, 700)))

    def set_hotkey(self, key: str):
        self.hotkey_name = key
        self.settings.data["hotkey"] = key
        self.settings.save()
        if self.hotkey:
            self.hotkey.set_key(key)
        self.foot.setText(FOOT.format(key=key))
        box = getattr(getattr(self, "settings_panel", None), "key_box", None)
        if box is not None and box.currentText() != key:
            box.setCurrentText(key)

    def toggle_visible(self):
        """Show/hide key: hide if showing, otherwise bring the window up on top of the game."""
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            if self.overlay.isChecked():
                # over the game, without stealing its keyboard
                self._apply_no_activate()
                winfocus.bring_to_top(int(self.winId()))
                QTimer.singleShot(150, lambda: winfocus.bring_to_top(int(self.winId())))
            else:
                self.raise_()
                self.activateWindow()
            self.search.setFocus()

    def set_step(self, key: str):
        self.step = key
        self.redraw()

    def state_of(self, slug: str) -> str | None:
        for key in ("ban", "ally", "enemy"):
            if slug in self.picks[key]:
                return key
        return None

    def _blocked_by_ban(self, slug: str, target: str) -> bool:
        """Banned heroes can't go on either team; unban them from the Bans row first."""
        if target != "ban" and slug in self.picks["ban"]:
            self.hint.setText(f"<span style='color:#ff4d5e;font-weight:600'>{self.by_slug[slug]['name']} is banned"
                              "</span> and can't be picked. Right-click it in Bans to unban.")
            return True
        return False

    def toggle(self, slug: str):
        target = self.selected[0] if self.selected else self.step
        if self._blocked_by_ban(slug, target):
            return
        if self.selected:
            self.swap(slug)
            return
        current = self.picks[self.step]
        if slug in current:
            current.remove(slug)
            self._note(self.step, f"− {self.by_slug[slug]['name']}")
        else:
            # A banned hero can't be on either team; both teams can have the same hero.
            others = ("ally", "enemy") if self.step == "ban" else ("ban",)
            for k in others:
                if slug in self.picks[k]:
                    self.picks[k].remove(slug)
            if len(current) >= STEP[self.step][2]:
                # Full team: a new hero most likely replaces someone of the same role.
                same = [i for i, s in enumerate(current) if self.by_slug[s]["role"] == self.by_slug[slug]["role"]]
                old = current.pop(same[-1] if same and self.step != "ban" else 0)
                self._note(self.step, f"{self.by_slug[old]['name']} → {self.by_slug[slug]['name']}")
            else:
                self._note(self.step, f"+ {self.by_slug[slug]['name']}")
            current.append(slug)
            if len(current) == STEP[self.step][2] and self.step in NEXT_STEP:
                self.step = NEXT_STEP[self.step]
        self.redraw()

    def remove(self, key: str, slug: str):
        if slug in self.picks[key]:
            self.picks[key].remove(slug)
            self._note(key, f"− {self.by_slug[slug]['name']}")
        self.selected = None
        self.redraw()

    def select_slot(self, key: str, index: int):
        """Click a filled slot to mark it for a swap; click an empty one to jump to that step."""
        if index >= len(self.picks[key]):
            self.selected = None
            self.step = key
        elif self.selected == (key, index):
            self.selected = None
        else:
            self.selected = (key, index)
        self.redraw()

    def swap(self, slug: str):
        key, index = self.selected
        team = self.picks[key]
        self.selected = None
        if slug in team:  # already there: just move it into this slot
            team.remove(slug)
            index = min(index, len(team))
        else:
            old = team.pop(index)
            self._note(key, f"{self.by_slug[old]['name']} → {self.by_slug[slug]['name']}")
        others = ("ally", "enemy") if key == "ban" else ("ban",)
        for k in others:
            if slug in self.picks[k]:
                self.picks[k].remove(slug)
        team.insert(index, slug)
        self.redraw()

    def _take_hint(self):
        role = self.role_hint.property("role")
        if role:
            self.role_chips[role].setChecked(True)
            self._set_suggest_role(role)

    def new_match(self, archive: bool = True):
        if archive:
            self._archive_unfinished()
        self.result_saved = False
        self.map_name = None
        self.mode_key = None
        self._swap_alert = None
        self.mini.alert.hide()
        self.tab_rows = {"ally": [None] * 6, "enemy": [None] * 6}
        for v in self.picks.values():
            v.clear()
        self.step = "ban"
        self.selected = None
        self.played = None
        self.changes.clear()
        self.prev_top = []
        self.redraw()

    # ---------- drawing ----------
    def _draw_strip(self):
        size = MiniOverlay.ICON
        pix = lambda slugs: [self.pix(x, size) for x in slugs]
        mine = ([self.played] if self.played in self.by_slug else []) + self.picks["ally"]

        def tips(side, slugs):
            out = []
            for x in slugs:
                who = self.name_of(side, x)
                out.append(self.by_slug[x]["name"] + (f"  ·  {who}" if who else ""))
            return out

        blocked = set(self.picks["ban"])
        self.counters = {}
        for e in self.picks["enemy"]:
            c = engine.counter_for(self.heroes, self.meta, e, blocked, self.settings.pool)
            if c:
                self.counters[e] = c
        enemy_pix, enemy_tips = [], tips("enemy", self.picks["enemy"])
        for i, e in enumerate(self.picks["enemy"]):
            c = self.counters.get(e)
            enemy_pix.append(with_badge(self.pix(e, size), self.pix(c[0], 14)) if c else self.pix(e, size))
            if c:
                why = "; ".join(c[1][:1])
                enemy_tips[i] += f"\nCounter: {self.by_slug[c[0]]['name']}" + (f" ({why})" if why else "")
        self.mini.set_teams([("BANS", "#ff4d5e", pix(self.picks["ban"]), 6),
                             ("ENEMY", "#ff9f1c", enemy_pix, 6),
                             ("TEAM", "#3d8bfd", pix(mine), 6)],
                            [[self.by_slug[x]["name"] for x in self.picks["ban"]], enemy_tips, tips("ally", mine)])

    def redraw(self):
        self._draw_strip()
        for i, (key, title, color, n) in enumerate(STEPS, 1):
            tr = self.team_rows[key]
            active = key == self.step
            tr.label.setText(f"<span style='color:{color};font-weight:700'>{i}. {title}</span><br>"
                             f"<span style='color:#8a8f98'>{len(self.picks[key])} / {n}"
                             f"{'  ·  3+3' if key == 'ban' else ''}</span>"
                             + (f"<br><span style='color:#ffd23f'>you: {self.by_slug[self.played]['name']}</span>"
                                if key == "ally" and self.played in self.by_slug else ""))
            tr.setStyleSheet(f"#teamrow{{background:{'#1d2129' if active else '#171a20'};"
                             f"border:1px solid {color if active else '#22262e'};"
                             f"border-left:4px solid {color};border-radius:10px;}}")
        title, color, _n = STEP[self.step]
        self.hint.setText(f"Adding to <span style='color:{color};font-weight:600'>{title}</span>: click a hero or type "
                          "its name  ·  click a slot to swap, right-click it to remove")
        if self.selected:
            k, i = self.selected
            self.hint.setText(f"<span style='color:#ffd23f;font-weight:600'>Swap:</span> click or type the hero replacing "
                              f"{self.by_slug[self.picks[k][i]]['name']}  ·  click the slot again to cancel")
        self._draw_ban_suggestions()
        for slug, hb in self.hero_buttons.items():
            st = self.state_of(slug)
            hb.setIcon(QIcon(decorate(self.pix(slug, TILE), st, slug in self.settings.pool)))
            hb.setStyleSheet("color:#6c7078;" if st == "ban" else (f"color:{STEP[st][1]};" if st else ""))
        for key, row in self.slot_rows.items():
            while row.count():
                w = row.takeAt(0).widget()
                if w:
                    w.deleteLater()
            n = max(STEP[key][2], len(self.picks[key]))
            for i in range(n):
                if key == "ban" and i == 3:
                    row.addSpacing(14)  # 3 bans per team
                btn = QToolButton()
                btn.setIconSize(QSize(SLOT, SLOT))
                btn.setFixedSize(SLOT + 4, SLOT + 4)
                btn.setStyleSheet("QToolButton{background:#1f232b;border:1px dashed #2d333d;border-radius:9px;}")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _=False, k=key, i=i: self.select_slot(k, i))
                if i < len(self.picks[key]):
                    slug = self.picks[key][i]
                    btn.setIcon(QIcon(decorate(self.pix(slug, SLOT), "ban" if key == "ban" else None)))
                    btn.setToolTip(f"{self.by_slug[slug]['name']}\nClick, then click the new hero to swap."
                                   "\nRight-click to remove.")
                    sel = self.selected == (key, i)
                    btn.setStyleSheet("QToolButton{background:transparent;border:%s;border-radius:9px;}"
                                      % ("2px solid #ffd23f" if sel else "none"))
                    btn.setContextMenuPolicy(Qt.CustomContextMenu)
                    btn.customContextMenuRequested.connect(lambda _p, k=key, s=slug: self.remove(k, s))
                row.addWidget(btn)
        self.update_results()

    def _draw_ban_suggestions(self):
        while self.ban_row.count():
            w = self.ban_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        show = self.step == "ban" and len(self.picks["ban"]) < STEP["ban"][2]
        self.ban_box.setVisible(show)
        if not show:
            return
        taken = self.picks["ban"] + self.picks["ally"] + self.picks["enemy"]
        stats = self.meta.get("heroes", {})
        for slug in engine.ban_suggestions(self.meta, self.heroes, taken, top=8):
            b = QToolButton()
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(34, 34))
            b.setFixedSize(44, 52)
            b.setIcon(QIcon(self.pix(slug, 34)))
            b.setText(f"{stats[slug]['banrate']:.0f}%")
            b.setToolTip(f"Ban {self.by_slug[slug]['name']} ({stats[slug]['banrate']:.1f}% ban rate)")
            b.setStyleSheet("QToolButton{background:transparent;border:none;color:#ff8a95;font-size:10px;}"
                            "QToolButton:hover{background:#2a1d22;border-radius:8px;}")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=slug: self._quick_ban(s))
            self.ban_row.addWidget(b)

    def _quick_ban(self, slug: str):
        self.selected = None
        self.step = "ban"
        self.toggle(slug)

    def update_results(self):
        while self.results.count():
            w = self.results.takeAt(0).widget()
            if w:
                w.deleteLater()
        enemies = [self.by_slug[s] for s in self.picks["enemy"]]
        self.comp.setText(engine.describe_comp(enemies) if enemies else
                          "Add enemy heroes to see counters. Until then, picks are by meta only.")
        allies = [self.by_slug[s] for s in self.picks["ally"]]
        needs = engine.missing_roles(allies) if len(allies) >= 4 else []
        need = needs[0] if needs else None
        if need and self.suggest_role not in needs:
            options = " or ".join(engine.ROLE_TAB[r] for r in needs)
            self.role_hint.setText(f"Your team is {engine.role_shape(allies)}  →  go {options}")
            self.role_hint.setProperty("role", need)
            self.role_hint.show()
        else:
            self.role_hint.hide()
        res = self._rank(self.suggest_role, top=5)
        top = [s.slug for s in res]
        new = {s for s in top[:3] if s not in self.prev_top[:3]} if self._mark_new and self.prev_top else set()
        self._mark_new = False
        self.prev_top = top
        for i, s in enumerate(res):
            self.results.addWidget(self._result_card(i, s, s.slug in new))
        self._draw_recent()
        self._draw_played()
        mine = ([self.played] if self.played in self.by_slug else []) + self.picks["ally"]
        ups = engine.active_teamups(mine, self.teamups)
        up_text = ("⚡ " + ", ".join(n for n, _m in ups[:3])) if ups else ""
        self.teamup_label.setText(f"<span style='color:#ffd23f'>{up_text}</span>" if up_text else "")
        self.teamup_label.setToolTip("\n".join(f"{n}: " + " + ".join(self.by_slug[x]["name"] for x in m)
                                               for n, m in ups))
        self.map_btn.setText("🗺 " + self.map_label())
        if hasattr(self, "mini"):
            stats = self.meta.get("heroes") or {}
            items = []
            for s in res[:3]:
                tier = stats.get(s.slug, {}).get("tier", "?")
                name = s.name + (" ⚡" if any(r.startswith("Team-Up") for r in s.reasons) else "")
                items.append((self.pix(s.slug, 36), name, tier, TIER_COLORS.get(tier, "#a0a4ab"), s.slug in new))
            self.mini.set_picks(items, engine.ROLE_TAB[self.suggest_role])
            info = [self.map_label()] if self.mode_key else []
            if up_text:
                info.append(up_text)
            self.mini.set_info("  ·  ".join(info))
            if self._swap_alert:
                self.mini.show_alert(self._swap_alert + "  " + self.switch_text())
                self._swap_alert = None

    def _rank(self, role: str, top: int | None) -> list[engine.Suggestion]:
        mode = self.maps.get("modes", {}).get(self.mode_key) if self.mode_key else None
        return engine.suggest(self.heroes, self.meta, self.picks["enemy"], self.picks["ban"], self.picks["ally"],
                              role=role, counter_weight=self.slider.value() / 10, top=top,
                              pool=self.settings.pool, only_pool=self.only_pool.isChecked() and top is not None,
                              personal=self._personal(), teamups=self.teamups, mode=mode)

    def switch_text(self) -> str:
        """After an enemy swap: should you switch from the hero you play?"""
        if not self.played:
            res = self._rank(self.suggest_role, top=1)
            return f"Best now: {res[0].name}" if res else ""
        role = self.by_slug[self.played]["role"]
        ranked = self._rank(role, top=None)
        advice = engine.switch_advice(ranked, self.played)
        if advice:
            return f"Switch to {self.by_slug[advice[0]]['name']}? (+{advice[1]:.1f})"
        return f"Stay on {self.by_slug[self.played]['name']}"

    # ---------- map / mode ----------
    def map_label(self) -> str:
        if not self.mode_key:
            return "Map: pick"
        mode = self.maps["modes"][self.mode_key]["name"]
        return f"{self.map_name} ({mode})" if self.map_name else mode

    def set_map(self, mode_key: str | None, map_name: str | None = None):
        self.mode_key = mode_key if mode_key in self.maps.get("modes", {}) else None
        self.map_name = map_name if self.mode_key else None
        self.update_results()

    def map_menu(self, parent: QMenu | None = None) -> QMenu:
        menu = QMenu("Map / mode", parent)
        a = menu.addAction("No map (meta + counters only)", lambda: self.set_map(None))
        a.setCheckable(True)
        a.setChecked(self.mode_key is None)
        for key, mode in self.maps.get("modes", {}).items():
            sub = menu.addMenu(mode["name"])
            act = sub.addAction(f"Any {mode['name']} map", lambda k=key: self.set_map(k))
            act.setCheckable(True)
            act.setChecked(self.mode_key == key and not self.map_name)
            sub.addSeparator()
            for m in self.maps.get("maps", []):
                if m["mode"] == key:
                    act = sub.addAction(m["name"], lambda k=key, n=m["name"]: self.set_map(k, n))
                    act.setCheckable(True)
                    act.setChecked(self.map_name == m["name"])
        return menu

    def _mini_menu(self, pos: QPoint):
        menu = QMenu()
        menu.addMenu(self.map_menu(menu))
        menu.addSeparator()
        menu.addAction("Won ✓", lambda: self.record_result(True))
        menu.addAction("Lost ✗", lambda: self.record_result(False))
        menu.addAction("New match", self.new_match)
        menu.addSeparator()
        menu.addAction("Open the app", lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        self._menu = menu
        menu.popup(pos)

    def _result_card(self, i: int, s: engine.Suggestion, new: bool = False) -> QWidget:
        w = QFrame()
        w.setObjectName("best" if i == 0 else "pick")
        played = s.slug == self.played
        border = "#2ecc9a" if played else ("#3d8bfd" if i == 0 else "transparent")
        w.setStyleSheet(f"#best{{background:#1f2a3a;border:1px solid {border};border-radius:10px;}}"
                        f"#pick{{background:#1d2129;border:1px solid {border};border-radius:10px;}}")
        w.setCursor(Qt.PointingHandCursor)
        w.setToolTip("Click if this is the hero you played (for your stats)")
        w.mousePressEvent = lambda _e, slug=s.slug: self.set_played(slug)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(6, 6, 8, 6)
        img = QLabel()
        img.setPixmap(decorate(self.pix(s.slug, 52 if i == 0 else 38), None, s.slug in self.settings.pool))
        lay.addWidget(img)
        col = QVBoxLayout()
        col.setSpacing(2)
        st = (self.meta.get("heroes") or {}).get(s.slug, {})
        tier = st.get("tier", "?")
        tc = TIER_COLORS.get(tier, "#a0a4ab")
        name = QLabel(f"<span style='font-size:{15 if i == 0 else 13}px;font-weight:700'>{i + 1}. {s.name}</span>"
                      f"&nbsp;&nbsp;<span style='background:{tc};color:#0f1115;font-weight:700'>&nbsp;{tier}&nbsp;"
                      "</span>"
                      + (f"&nbsp;&nbsp;<span style='color:#8a8f98'>{st['winrate']:.1f}% WR</span>" if st else "")
                      + ("&nbsp;&nbsp;<span style='color:#2ecc9a;font-weight:700'>NEW</span>" if new else "")
                      + ("&nbsp;&nbsp;<span style='color:#2ecc9a'>▶ played</span>" if played else ""))
        col.addWidget(name)
        why = s.reasons[1:]
        text = "  ·  ".join(why) if why else "Strong in the current meta"
        if s.confidence == "low" and why:
            text += "  ·  matchup is a rough guess"
        reason = QLabel(text, wordWrap=True)
        reason.setStyleSheet("color:#a9aeb6;font-size:11px;")
        col.addWidget(reason)
        lay.addLayout(col, 1)
        return w

    # ---------- recent changes, history, mini overlay ----------
    def _note(self, key: str, text: str):
        if key == "ban":
            return
        who = "Enemy" if key == "enemy" else "Team"
        if key == "enemy" and "→" in text:
            self._swap_alert = f"⚠ Enemy swap: {text}."
        self.changes.append((time.time(), f"{who}: {text}"))
        self.changes = self.changes[-3:]
        self._mark_new = True

    def _draw_recent(self):
        if not self.changes:
            self.recent.hide()
            return
        now = time.time()
        lines = []
        for t, text in reversed(self.changes):
            age = int(now - t)
            when = f"{age}s" if age < 60 else f"{age // 60}m"
            lines.append(f"↻ {text} <span style='color:#5d626b'>· {when}</span>")
        self.recent.setText("<br>".join(lines))
        self.recent.show()

    def _personal(self) -> dict[str, tuple[float, int, int]]:
        """Your record per hero: W-L imported from your rivalsdata profile, plus games you logged
        with Won/Lost after that import (so the same game isn't counted twice)."""
        prof = self.settings.data.get("profile_records", {})
        since = self.settings.data.get("profile_records_t", 0) if prof else 0
        out = {}
        for h in self.heroes:
            pw, pl = prof.get(h["slug"], (0, 0))
            lw, ll = self.history.hero_record(h["slug"], since)
            w, l = pw + lw, pl + ll
            if w + l:
                out[h["slug"]] = (history.record_bonus(w, l), w, l)
        return out

    def set_played(self, slug: str):
        self.played = None if self.played == slug else slug
        self.redraw()

    def _draw_played(self):
        name = self.by_slug[self.played]["name"] if self.played else None
        self.played_label.setText(f"Played: <b>{name}</b>" if name else "Click the hero you played, then:")

    def record_result(self, won: bool):
        enemies = [self.by_slug[s] for s in self.picks["enemy"]]
        style = history.comp_style(engine.describe_comp(enemies)) if enemies else "Unknown"
        self.history.record(self.played, won, list(self.picks["ally"]), list(self.picks["enemy"]),
                            list(self.picks["ban"]), style, self.mode_key, self.map_name)
        name = self.by_slug[self.played]["name"] if self.played else "no hero marked"
        self.new_match(archive=False)
        self.hint.setText(f"<span style='color:#2ecc9a;font-weight:600'>Saved: {'win' if won else 'loss'} "
                          f"({name}).</span> New match started.")

    def _archive_unfinished(self) -> bool:
        """Save the current comps with no result when a match is left without Won / Lost, so every
        match lands in the history. Needs at least 3 heroes per team to count as a real match."""
        if self.result_saved or len(self.picks["enemy"]) < 3 or len(self.picks["ally"]) + bool(self.played) < 3:
            return False
        enemies = [self.by_slug[s] for s in self.picks["enemy"]]
        self.history.record(self.played, None, list(self.picks["ally"]), list(self.picks["enemy"]),
                            list(self.picks["ban"]), history.comp_style(engine.describe_comp(enemies)),
                            self.mode_key, self.map_name, auto=True)
        self.result_saved = True
        return True

    def is_new_match(self, r: "scoreboard.Reading") -> bool:
        """A Tab read whose two teams are almost all different heroes: the last match is over."""
        if not r.slots or len(self.picks["enemy"]) < 4:
            return False
        seen = {"ally": set(), "enemy": set()}
        for sl in r.slots:
            if sl.slug not in (None, scoreboard.HIDDEN, scoreboard.EMPTY):
                seen[sl.side].add(sl.slug)
        if len(seen["enemy"]) < 4:
            return False
        old_allies = set(self.picks["ally"]) | ({self.played} if self.played else set())
        return (len(seen["enemy"] & set(self.picks["enemy"])) <= 1
                and len(seen["ally"] & old_allies) <= 2)

    # ---------- Tab scoreboard (opt-in) ----------
    def set_tab_read(self, on: bool, save: bool = True):
        if save:
            self.settings.data["tab_read"] = on
            self.settings.save()
            if on and not self.mini_action.isChecked():
                self.mini_action.setChecked(True)  # the strip is where Tab results show up in game
        (self.tab_watcher.start if on else self.tab_watcher.stop)()

    last_reading = None
    last_capture = None
    tab_rows: dict = {}

    def tab_status_text(self) -> str:
        if not self.settings.data.get("tab_read"):
            return "Tab reading: off  ·  turn it on in ⚙ → Tab scoreboard"
        text = f"Tab reading: on  ·  {self.tab_watcher.status}"
        r = self.last_reading
        if r is not None:
            text += (f"  ·  last read: {r.found} known, {r.unknown} to teach"
                     + (f", {r.hidden} hidden" if r.hidden else ""))
            if r.unknown:
                text += "  ·  click here to teach them"
        return text

    def _draw_tab_status(self):
        self.tab_label.setText(self.tab_status_text())
        if self.settings.data.get("tab_read"):
            st = self.tab_watcher.status
            r = self.last_reading
            if r is not None and r.unknown:
                st += f"  ·  {r.unknown} not learned (open the app: ⚙ → Tab scoreboard)"
            self.mini.status.setText(st)
        else:
            self.mini.status.setText("Tab reading is off (⚙ → Tab scoreboard)")

    def scoreboard_layout(self) -> scoreboard.Layout | None:
        return (scoreboard.Layout.load(self.dir / "scoreboard_layout.json")
                or scoreboard.Layout.load(data_store.PACKAGE_DATA / "scoreboard_layout.json"))

    @property
    def matcher(self) -> scoreboard.Matcher:
        if self._matcher is None:
            layout = self.scoreboard_layout()
            self._matcher = scoreboard.Matcher(scoreboard.Matcher.load_refs(self.dir / "scoreboard_refs.json"),
                                               layout.hidden if layout else None)
            self._matcher.set_icons({s: p.toImage() for s, p in self.images.items()})
            self.icon_files_bad = []
            for folder in (data_store.PACKAGE_DATA / "scoreboard_icons", self.dir / "scoreboard_icons"):
                refs, bad = scoreboard.load_icon_folder(folder, self.heroes)
                self._matcher.refs.extend(refs)
                self.icon_files_bad += bad
        return self._matcher

    capture_blank = False

    def on_scoreboard(self, img: QImage, test: bool = False):
        if self.settings.data.get("tab_save") or test:
            scoreboard.save_capture(self.dir / "tab_captures", img)
        layout = self.scoreboard_layout()
        if layout is None or img.isNull():
            return
        self.last_capture = img
        self._read_names(img, layout)
        small = img.scaled(32, 18)
        self.capture_blank = all(small.pixelColor(x, y).value() < 8 for x in range(32) for y in range(18))
        self.last_reading = scoreboard.read(img, layout, self.matcher)
        if self.settings_panel.isVisible():
            self.settings_panel.refresh_teach()
            self.settings_panel._diag()
        self.apply_reading(self.last_reading)

    def download_icons(self):
        """Fetch the in-game avatars from rivalskins.com into this computer's icons folder (background)."""
        folder = self.dir / "scoreboard_icons"

        def job():
            try:
                new, have = scoreboard.download_avatars(folder)
                self.bus.icons_ready.emit(f"Downloaded {new} hero icons ({have} were already there).")
            except Exception as e:
                self.bus.icons_ready.emit(f"Couldn't download the icons ({type(e).__name__}).")

        self.pool.submit(job)

    tab_names: dict = {}

    def _read_names(self, img: QImage, layout):
        """Player names (Windows OCR) in the background; they show up as tooltips and in the teach list."""
        if not ocr.available():
            return
        pngs = scoreboard.name_pngs(img, layout)
        self.pool.submit(lambda: self.bus.names_ready.emit(
            {side: ocr.read_names(pngs[side]) for side in ("ally", "enemy")}))

    def _names_ready(self, names: dict):
        self.tab_names = names
        me = (self.settings.data.get("profile") or {}).get("name", "")
        r = self.last_reading
        if me and r is not None and r.me_row is None:
            # no gold row found: your profile name tells which row is you
            for i, n in enumerate(names.get("ally", [])):
                if ocr.same_name(n, me):
                    r.me_row = i
                    self.apply_reading(r)
                    break
        self.redraw()

    def name_of(self, side: str, slug: str) -> str:
        rows = self.tab_rows.get(side, [])
        names = self.tab_names.get(side, [])
        for i, s in enumerate(rows):
            if s == slug and i < len(names):
                return names[i]
        return ""

    def teach(self, labels: list[str | None]) -> int:
        """Learn the last Tab read's portraits: labels[i] is a hero slug, scoreboard.HIDDEN or None (skip).
        Then read that screenshot again. Returns how many new looks were learned."""
        r = getattr(self, "last_reading", None)
        if r is None:
            return 0
        n = sum(self.matcher.learn(lab, slot.sig) for slot, lab in zip(r.slots, labels)
                if lab and lab not in (scoreboard.HIDDEN, scoreboard.EMPTY))
        self.matcher.save(self.dir / "scoreboard_refs.json")
        self.on_scoreboard(self.last_capture)
        return n

    def apply_reading(self, r: "scoreboard.Reading"):
        """Update both teams from one Tab read, row by row.

        A recognised portrait replaces what that row had (a swap shows up in Recent changes and gets
        NEW in Best picks). A "?" row is emptied. A portrait the app doesn't know yet keeps the hero that
        row had before, so a half-taught read never wipes heroes you already have.
        """
        if r.slots and all(sl.slug == scoreboard.EMPTY for sl in r.slots):
            self.tab_watcher.status = time.strftime("%H:%M:%S") + "  no scoreboard on screen: nothing changed"
            return
        if r.found == 0 and not r.hidden:
            if r.unknown:
                self.hint.setText(f"Tab: {r.unknown} portraits not learned yet. Teach them once in "
                                  "⚙ → Tab scoreboard.")
            else:
                self.hint.setText("Couldn't read the Tab scoreboard. Try holding Tab a bit longer.")
            return
        if self.is_new_match(r):
            self.new_match()  # saves the last match to the history (result unknown) first
            self.hint.setText("New match seen on Tab: the last one was saved to My stats.")
        bans = set(self.picks["ban"])
        name = lambda slug: self.by_slug[slug]["name"]
        if r.slots:
            for slot in r.slots:
                rows = self.tab_rows[slot.side]
                old = rows[slot.index]
                if slot.slug in (scoreboard.HIDDEN, scoreboard.EMPTY):
                    rows[slot.index] = None
                elif slot.slug and slot.slug not in bans:
                    rows[slot.index] = slot.slug
                    if old and old != slot.slug and not (slot.side == "ally" and slot.index == r.me_row):
                        self._note(slot.side, f"{name(old)} → {name(slot.slug)}")
            new_teams = {
                "ally": [s for i, s in enumerate(self.tab_rows["ally"]) if s and i != r.me_row],
                "enemy": [s for s in self.tab_rows["enemy"] if s],
            }
            if r.me_row is not None and self.tab_rows["ally"][r.me_row]:
                self.played = self.tab_rows["ally"][r.me_row]
        else:  # a reading without slot details (tests, older callers)
            new_teams = {"ally": [x for x in r.allies if x not in bans], "enemy": [x for x in r.enemies if x not in bans]}
            if r.me:
                self.played = r.me
        for key in ("ally", "enemy"):
            new = new_teams[key][:STEP[key][2]]
            old = self.picks[key]
            gone = [x for x in old if x not in new]
            for slug in new:
                if slug in old:
                    continue
                same = [g for g in gone if self.by_slug[g]["role"] == self.by_slug[slug]["role"]]
                if same:
                    gone.remove(same[0])
                    if not r.slots:
                        self._note(key, f"{name(same[0])} → {name(slug)}")
                elif not r.slots or not any(c[1].endswith(name(slug)) for c in self.changes[-3:]):
                    self._note(key, f"+ {name(slug)}")
            self.picks[key] = list(new)
        self.selected = None
        self.step = "enemy"
        msg = f"Tab {time.strftime('%H:%M:%S')}: {len(self.picks['ally']) + bool(self.played)} + {len(self.picks['enemy'])} heroes"
        if r.hidden:
            msg += f"  ·  {r.hidden} enemy not shown yet"
        if r.unknown:
            msg += f"  ·  {r.unknown} to teach in ⚙ → Tab scoreboard"
        self.redraw()
        self.hint.setText(msg)  # after redraw, which rewrites the hint

    def show_stats(self):
        self.open_settings("My stats")

    def reset_stats(self, confirm: bool = True) -> bool:
        """Forget logged matches and the imported profile W-L."""
        if confirm and QMessageBox.question(
                self, "Reset stats", "Delete all saved wins and losses? This can't be undone in the app.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return False
        self.history.reset()
        self.settings.data.pop("profile_records", None)
        self.settings.data.pop("profile_records_t", None)
        self.settings.save()
        self.update_results()
        self.hint.setText("Stats reset")
        return True

    def _set_mini(self, on: bool, save: bool = True):
        if save:
            self.settings.data["mini"] = on
            self.settings.save()
        if on:
            if not self.settings.data.get("mini_pos"):
                geo = QApplication.primaryScreen().availableGeometry()
                self.mini.move(geo.center().x() - 200, geo.top() + 12)
            self.update_results()
            self.mini.show()
            winfocus.set_no_activate(int(self.mini.winId()), True)
            winfocus.bring_to_top(int(self.mini.winId()))
        else:
            self.mini.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "settings_panel"):
            self.settings_panel.setGeometry(self.centralWidget().rect())

    tray = None
    quitting = False

    def setup_tray(self):
        """Icon in the Windows tray: the window's X only hides the app; Quit is in the tray menu."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(QIcon(str(data_store.PACKAGE_DATA / "logo.png")), self)
        self.tray.setToolTip(f"Rivals DPS Pick {__version__}")
        menu = QMenu()
        menu.addAction("Show / hide", self.toggle_visible)
        menu.addAction("Settings", lambda: (self.toggle_visible() if not self.isVisible() else None,
                                            self.open_settings()))
        menu.addSeparator()
        menu.addAction("Quit", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.toggle_visible()
                                    if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()

    def quit_app(self):
        self.quitting = True
        self.close()

    def closeEvent(self, e):
        if self.tray is not None and not self.quitting:
            e.ignore()
            self.hide()
            if not self.settings.data.get("tray_hint_shown"):
                self.tray.showMessage("Rivals DPS Pick", "Still running here. Right-click the icon to quit.",
                                      QSystemTrayIcon.Information, 4000)
                self.settings.data["tray_hint_shown"] = True
                self.settings.save()
            return
        self.mini.close()
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(e)
        QApplication.quit()

    def _mini_moved(self, x: int, y: int):
        self.settings.data["mini_pos"] = [x, y]
        self.settings.save()

    # ---------- profile & pool ----------
    def toggle_pool(self, slug: str):
        self.settings.toggle_pool(slug)
        self.redraw()

    def pool_candidates(self, text: str, page_html: str = "") -> list[tuple[str, str]]:
        """(slug, reason) from the pasted profile (icons in its HTML, else names in its text),
        then heroes you logged 3+ games on."""
        out: list[tuple[str, str]] = []
        self.detected_records = {}
        icons = []
        if page_html:
            try:  # kept so a failed detection can be sent to the developer
                (self.dir / "last_profile_paste.html").write_text(page_html, encoding="utf-8")
                (self.dir / "last_profile_paste.txt").write_text(text, encoding="utf-8")
            except OSError:
                pass
            icons = profile.heroes_in_html(profile.heroes_section(page_html), self.heroes)
            if not icons:
                icons = profile.heroes_in_html(page_html, self.heroes)
        if icons:
            recs = profile.heroes_section_records(text)
            n = min(len(recs), len(icons))
            if n:
                self.detected_records = {s: list(r) for s, r in zip(icons[:n], recs[:n])}
                pairs = sorted(zip(icons[:n], recs[:n]), key=lambda p: -(p[1][0] + p[1][1]))
                out = [(s, f"{w}W {l}L on profile") for s, (w, l) in pairs]
                out += [(s, "on profile") for s in icons[n:]]
            else:
                out = [(s, "on profile") for s in icons]
        elif text.strip():
            out = [(slug, f"{n} matches on profile" if n else "on profile")
                   for slug, n in profile.heroes_in_text(text, self.heroes)]
        seen = {s for s, _ in out}
        for slug, (w, l) in self.history.summary()["heroes"]:
            if slug not in seen and slug in self.by_slug and w + l >= 3:
                out.append((slug, f"you logged {w}W {l}L"))
        return out

    def apply_pool(self, slugs: list[str], replace: bool):
        if getattr(self, "detected_records", None):
            self.settings.data["profile_records"] = self.detected_records
            self.settings.data["profile_records_t"] = int(time.time())
        if replace:
            self.settings.pool.clear()
        for s in slugs:
            if s not in self.settings.pool:
                self.settings.pool.append(s)
        self.settings.save()
        self.redraw()
        self.hint.setText(f"Hero pool: {len(self.settings.pool)} heroes")

    def import_pool(self):
        self.open_settings("Hero pool")

    def ask_profile(self):
        self.open_settings("Profile")

    def open_settings(self, page: str = "Display"):
        self.settings_panel.open(page)

    def set_profile(self, text: str) -> str:
        """Link (or with empty text, unlink) a rivalsdata profile. Returns a status line."""
        if not text.strip():
            self.settings.data.pop("uid", None)
            self.settings.data.pop("profile", None)
            self.settings.save()
            self._show_profile(None)
            return "Profile unlinked."
        uid = profile.parse_uid(text)
        if not uid:
            return "That's not a valid profile link or UID."
        self.settings.data["uid"] = uid
        self.settings.save()
        self.refresh_profile()
        return f"Linked UID {uid}. Loading…"

    def refresh_profile(self):
        uid = self.settings.data["uid"]
        self.profile_btn.setText("Loading profile…")

        def job():
            try:
                self.bus.profile_ready.emit(profile.fetch_profile(uid), "")
            except Exception as e:
                self.bus.profile_ready.emit({}, type(e).__name__)

        self.pool.submit(job)

    def _profile_ready(self, prof: dict, error: str):
        if prof:
            self.settings.data["profile"] = prof
            self.settings.save()
        self._show_profile(self.settings.data.get("profile"), error)

    def _show_profile(self, prof: dict | None, error: str = ""):
        if not prof:
            self.profile_btn.setText("Couldn't load profile" if error else "Link profile")
            return
        bits = [prof.get("name", "?")]
        if prof.get("rank"):
            bits.append(prof["rank"])
        if "winrate" in prof:
            bits.append(f"{prof['winrate']}% WR")
        self.profile_btn.setText("  ·  ".join(bits))
        self.profile_btn.setToolTip(f"rivalsdata.com/player/{prof.get('uid', '')}\nClick to change"
                                    + (f"\n(offline: showing saved profile)" if error else ""))

    # ---------- meta ----------
    def refresh_meta(self, force: bool):
        self.status.setToolTip("Updating meta…")
        self.status.setStyleSheet("color:#8a8f98;")

        def job():
            meta, msg = scraper.get_meta(self.dir / "meta_cache.json", self.snapshot, force=force)
            self.bus.meta_ready.emit(meta, msg)

        self.pool.submit(job)

    def _meta_ready(self, meta: dict, msg: str):
        old = self.meta
        changes = scraper.tier_changes(old, meta) if old.get("fetched_at") != meta.get("fetched_at") else []
        if changes and old is not self.snapshot:
            names = [f"{self.by_slug[s]['name']} {a}→{b}" for s, a, b in changes if s in self.by_slug]
            text = "Meta updated: " + ", ".join(names[:4]) + (f" +{len(names) - 4} more" if len(names) > 4 else "")
            msg += "\n" + text
            self.hint.setText(text)
            if self.mini.isVisible():
                self.mini.show_alert(text, seconds=10)
        self.meta = meta
        live = msg.startswith("Meta")
        self.status.setText("●  live meta" if live else "●  offline meta")
        self.status.setStyleSheet(f"color:{'#2ecc9a' if live else '#ffb020'};font-size:11px;")
        self.status.setToolTip(msg)
        self.update_results()

    # ---------- app updates ----------
    def check_updates(self, silent: bool):
        def job():
            self.bus.update_ready.emit((updater.check(), silent))

        self.pool.submit(job)

    def _update_ready(self, payload):
        info, silent = payload
        self.update_info = info
        can = info.available and updater.can_self_update()
        self.update_btn.setVisible(can)
        self.update_btn.setToolTip(info.message)
        if not silent:
            text = info.message
            if info.available and not updater.can_self_update():
                text += " (Updates install only in the .exe build.)"
            elif can:
                text += " Press ⬆ Update in the header."
            self.settings_panel.show_update_result(text)

    def install_update(self):
        if not self.update_info or not self.update_info.available:
            return
        self.update_btn.setText("Downloading…")
        self.update_btn.setEnabled(False)
        QApplication.processEvents()
        try:
            updater.install(self.update_info.url)
        except Exception as e:
            self.update_btn.setText("⬆ Update")
            self.update_btn.setEnabled(True)
            QMessageBox.warning(self, "Update failed", f"Couldn't download the update ({type(e).__name__}).")
            return
        QApplication.quit()  # the swap script replaces the exe and starts the new version


def _crash_log():
    """Write any crash to crash.log in the data folder, so a silent close can be explained."""
    import faulthandler
    import traceback
    path = data_store.user_dir() / "crash.log"
    try:
        f = open(path, "a", encoding="utf-8")
        faulthandler.enable(f)
    except OSError:
        return

    def hook(kind, value, tb):
        f.write(time.strftime("\n%Y-%m-%d %H:%M:%S ") + f"v{__version__}\n")
        f.write("".join(traceback.format_exception(kind, value, tb)))
        f.flush()

    sys.excepthook = hook


def main():
    _crash_log()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(str(data_store.PACKAGE_DATA / "logo.png")))
    w = Window()
    w._on_top(w.overlay.isChecked(), show=False)
    w.setup_tray()
    w.show()
    from .hotkey import GlobalHotkey
    hk = GlobalHotkey(w.hotkey_name, w.toggle_visible, app)
    w.hotkey = hk
    code = app.exec()
    hk.unregister()
    sys.exit(code)


if __name__ == "__main__":
    main()
