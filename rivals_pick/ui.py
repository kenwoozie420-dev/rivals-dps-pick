"""Desktop window (PySide6): Ban -> Your team -> Enemy team, then pick suggestions.

Everything is entered by hand. The app never reads the game's memory,
network traffic or screen, so it can't trip anti-cheat.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QIcon, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QInputDialog, QLineEdit, QMainWindow, QPushButton, QScrollArea, QSlider, QToolButton, QVBoxLayout,
                               QWidget)

from . import __version__, data_store, engine, portraits, profile, scraper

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
TILE = 64
GRID_COLS = 8

QSS = """
* { font-family: 'Segoe UI', 'Inter', sans-serif; color: #e6e8eb; }
QMainWindow, #root { background: #0f1115; }
#card { background: #171a21; border: 1px solid #23272f; border-radius: 12px; }
#title { font-size: 20px; font-weight: 700; }
#muted { color: #8a8f98; }
#pill { background: #1f232b; border-radius: 10px; padding: 4px 10px; color: #a9aeb6; }
QLineEdit { background: #1f232b; border: 1px solid #2a2f38; border-radius: 8px; padding: 6px 10px; }
QPushButton { background: #232832; border: 1px solid #2d333d; border-radius: 8px; padding: 6px 12px; }
QPushButton:hover { background: #2b313c; }
QPushButton#chip { border-radius: 14px; padding: 4px 12px; }
QPushButton#chip:checked { background: #e6e8eb; color: #0f1115; border-color: #e6e8eb; }
QPushButton#step { text-align: left; padding: 10px 14px; border-radius: 10px; font-size: 14px; }
QToolButton#hero { background: transparent; border: none; border-radius: 10px; padding: 4px; font-size: 11px; }
QToolButton#hero:hover { background: #1f232b; }
QCheckBox::indicator { width: 16px; height: 16px; }
QSlider::groove:horizontal { height: 4px; background: #2a2f38; border-radius: 2px; }
QSlider::handle:horizontal { background: #e6e8eb; width: 14px; margin: -6px 0; border-radius: 7px; }
QScrollArea, QScrollArea > QWidget > QWidget { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #2a2f38; border-radius: 4px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QToolTip { background: #232832; color: #e6e8eb; border: 1px solid #2d333d; }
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


class Bus(QObject):
    portrait_ready = Signal(str, str)  # slug, path
    meta_ready = Signal(dict, str)
    profile_ready = Signal(dict, str)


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
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setIconSize(QSize(TILE, TILE))
        self.setFixedSize(TILE + 26, TILE + 34)
        self.setCursor(Qt.PointingHandCursor)
        name = hero["name"].replace(" (Vanguard)", " (T)").replace(" (Duelist)", " (D)").replace(" (Strategist)", " (S)")
        self.setText(name if len(name) <= 13 else name[:12] + "…")
        self.setToolTip(f"{hero['name']} · {ROLE_TITLES[hero['role']]}\nRight-click: add to / remove from your hero pool")


class Window(QMainWindow):
    def __init__(self, fetch_portraits: bool = True):
        super().__init__()
        self.setWindowTitle(f"Rivals DPS Pick {__version__}")
        self.resize(1340, 840)
        self.dir = data_store.user_dir()
        self.pdir = portraits.portrait_dir(self.dir)
        self.heroes = sorted(data_store.load_heroes(self.dir), key=lambda h: h["name"])
        self.by_slug = {h["slug"]: h for h in self.heroes}
        self.snapshot = data_store.load_snapshot()
        self.meta = self.snapshot
        self.picks: dict[str, list[str]] = {k: [] for k, *_ in STEPS}
        self.step = "ban"
        self.selected: tuple[str, int] | None = None  # slot picked for a quick swap
        self.role_filter = "all"
        self.suggest_role = "duelist"
        self.images: dict[str, QPixmap] = {}
        self.bus = Bus()
        self.bus.portrait_ready.connect(self._portrait_ready)
        self.bus.meta_ready.connect(self._meta_ready)
        self.bus.profile_ready.connect(self._profile_ready)
        self.settings = profile.Settings(self.dir / "settings.json")
        self.pool = ThreadPoolExecutor(max_workers=4)
        for h in self.heroes:
            local = portraits.local_portrait(self.pdir, h["slug"])
            if local:
                self._load_image(h["slug"], str(local))
        self._build()
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.new_match)
        self.refresh_meta(force=False)
        self._show_profile(self.settings.data.get("profile"))
        if self.settings.data.get("uid"):
            self.refresh_profile()
        if fetch_portraits:
            self._fetch_missing_portraits()
        self.redraw()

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
        outer.setContentsMargins(16, 14, 16, 10)
        outer.setSpacing(12)

        head = QHBoxLayout()
        head.addWidget(QLabel("Rivals DPS Pick", objectName="title"))
        self.status = QLabel("Loading meta…", objectName="pill")
        head.addWidget(self.status)
        head.addStretch()
        self.profile_btn = QPushButton("Link rivalsdata profile")
        self.profile_btn.setCursor(Qt.PointingHandCursor)
        self.profile_btn.clicked.connect(self.ask_profile)
        head.addWidget(self.profile_btn)
        self.overlay = QCheckBox("Overlay  (F12)")
        self.overlay.setToolTip("Keep the window on top of the game and slightly see-through.\n"
                                "F12 shows/hides it from inside the game (borderless or windowed mode).")
        self.overlay.setChecked(self.settings.data.get("overlay", True))
        self.overlay.toggled.connect(self._on_top)
        head.addWidget(self.overlay)
        b = QPushButton("Update meta")
        b.clicked.connect(lambda: self.refresh_meta(force=True))
        head.addWidget(b)
        b = QPushButton("New match  (Ctrl+R)")
        b.clicked.connect(self.new_match)
        head.addWidget(b)
        outer.addLayout(head)

        steps = QHBoxLayout()
        steps.setSpacing(10)
        self.step_buttons: dict[str, QPushButton] = {}
        for key, *_ in STEPS:
            sb = QPushButton(objectName="step")
            sb.setCursor(Qt.PointingHandCursor)
            sb.clicked.connect(lambda _=False, k=key: self.set_step(k))
            self.step_buttons[key] = sb
            steps.addWidget(sb, 1)
        outer.addLayout(steps)

        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)

        grid_card = QFrame(objectName="card")
        gl = QVBoxLayout(grid_card)
        gl.setContentsMargins(14, 12, 14, 12)
        bar = QHBoxLayout()
        self.hint = QLabel(objectName="muted", wordWrap=True)
        bar.addWidget(self.hint, 1)
        group = QButtonGroup(self)
        self.filter_chips: list[QPushButton] = []
        for key, label in (("all", "All"), ("vanguard", "Vanguard"), ("duelist", "Duelist"),
                           ("strategist", "Strategist")):
            c = QPushButton(label, objectName="chip", checkable=True, checked=key == "all")
            c.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            group.addButton(c)
            bar.addWidget(c)
            self.filter_chips.append(c)
        gl.addLayout(bar)
        qb = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Type a hero, Enter to add  ·  1–6 = enemy slot, Ctrl+1–5 = your slot, "
                                                "Esc = back to game")
        self.search.textChanged.connect(lambda _t: self._on_search())
        self.search.installEventFilter(self)
        qb.addWidget(self.search, 1)
        self.compact = QCheckBox("Compact")
        self.compact.setToolTip("Hide the portrait grid: only slots, typing and picks")
        self.compact.setChecked(self.settings.data.get("compact", False))
        self.compact.toggled.connect(self._set_compact)
        qb.addWidget(self.compact)
        gl.addLayout(qb)
        self.match_box = QWidget()
        mb = QHBoxLayout(self.match_box)
        mb.setContentsMargins(0, 2, 0, 2)
        mb.setSpacing(4)
        self.match_row = QHBoxLayout()
        self.match_row.setSpacing(4)
        mb.addLayout(self.match_row)
        mb.addStretch()
        self.match_box.hide()
        gl.addWidget(self.match_box)
        self.ban_box = QWidget()
        bb = QHBoxLayout(self.ban_box)
        bb.setContentsMargins(4, 4, 4, 4)
        bb.setSpacing(6)
        bb.addWidget(QLabel("<span style='color:#ff4d5e;font-weight:600'>Most banned</span>"
                            "<br><span style='color:#8a8f98;font-size:11px'>one click to ban</span>"))
        self.ban_row = QHBoxLayout()
        self.ban_row.setSpacing(4)
        bb.addLayout(self.ban_row)
        bb.addStretch()
        gl.addWidget(self.ban_box)
        scroll = QScrollArea()
        self.scroll = scroll
        self.grid_card = grid_card
        scroll.setWidgetResizable(True)
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setSpacing(4)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        scroll.setWidget(holder)
        gl.addWidget(scroll, 1)
        self.compact_spacer = QLabel(
            "<div style='color:#8a8f98;line-height:160%'><b style='color:#e6e8eb'>Keyboard</b><br>"
            "<b>1–6</b> select an enemy slot, then type the new hero + <b>Enter</b><br>"
            "<b>Ctrl+1–5</b> same for your team<br>"
            "Type a hero + <b>Enter</b> adds it to the current step<br>"
            "<b>Esc</b> clears, then hides the window (back to game)<br>"
            "<b>F12</b> shows / hides the window<br>"
            "Short names work: <i>sl</i> Star-Lord, <i>ws</i> Winter Soldier, <i>cnd</i> Cloak & Dagger</div>")
        self.compact_spacer.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.compact_spacer.setWordWrap(True)
        gl.addWidget(self.compact_spacer, 1)
        body.addWidget(grid_card, 1)

        self.hero_buttons: dict[str, HeroButton] = {}
        for h in self.heroes:
            hb = HeroButton(h)
            hb.clicked.connect(lambda _=False, s=h["slug"]: self.toggle(s))
            hb.right_clicked.connect(self.toggle_pool)
            self.hero_buttons[h["slug"]] = hb

        side = QVBoxLayout()
        side.setSpacing(12)
        body.addLayout(side)
        teams = QFrame(objectName="card")
        teams.setFixedWidth(440)
        tl = QVBoxLayout(teams)
        tl.setContentsMargins(14, 12, 14, 12)
        tl.setSpacing(6)
        self.slot_rows: dict[str, QHBoxLayout] = {}
        for key, title, color, _n in STEPS:
            extra = " <span style='color:#6c7078'>(3 + 3)</span>" if key == "ban" else ""
            tl.addWidget(QLabel(f"<span style='color:{color};font-weight:600'>{title}</span>{extra}"))
            row = QHBoxLayout()
            row.setSpacing(4)
            row.setAlignment(Qt.AlignLeft)
            self.slot_rows[key] = row
            tl.addLayout(row)
        side.addWidget(teams)

        res = QFrame(objectName="card")
        res.setFixedWidth(440)
        rl = QVBoxLayout(res)
        rl.setContentsMargins(14, 12, 14, 12)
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
        cr = QHBoxLayout()
        self.comp = QLabel(objectName="muted", wordWrap=True)
        cr.addWidget(self.comp, 1)
        self.only_pool = QCheckBox("Only my pool")
        self.only_pool.setToolTip("Only suggest heroes you starred (right-click a portrait)")
        self.only_pool.toggled.connect(lambda _on: self.update_results())
        cr.addWidget(self.only_pool)
        rl.addLayout(cr)
        self.role_hint = QPushButton(objectName="hint")
        self.role_hint.setCursor(Qt.PointingHandCursor)
        self.role_hint.setStyleSheet("QPushButton#hint{background:#2a2412;border:1px solid #6b5a1e;color:#ffd23f;"
                                     "text-align:left;padding:6px 10px;border-radius:8px;}")
        self.role_hint.clicked.connect(self._take_hint)
        self.role_hint.hide()
        rl.addWidget(self.role_hint)
        sl = QHBoxLayout()
        sl.addWidget(QLabel("Meta", objectName="muted"))
        self.slider = QSlider(Qt.Horizontal, minimum=0, maximum=30, value=15)
        self.slider.valueChanged.connect(lambda _v: self.update_results())
        sl.addWidget(self.slider)
        sl.addWidget(QLabel("Counters", objectName="muted"))
        rl.addLayout(sl)
        self.results = QVBoxLayout()
        self.results.setSpacing(8)
        rl.addLayout(self.results)
        rl.addStretch()
        side.addWidget(res, 1)

        foot = QLabel("F12: show/hide   ·   Manual input only: this app does not read the game.   Meta: rivalsdata.com   ·   Portraits: "
                      "Marvel Rivals wiki   ·   Not affiliated with NetEase or Marvel.", objectName="muted")
        foot.setStyleSheet("font-size: 11px;")
        outer.addWidget(foot)
        self._layout_grid()
        self._set_compact(self.compact.isChecked(), save=False)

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
        for role in roles:
            members = [h for h in self.heroes if h["role"] == role and (not q or q in h["name"].lower())]
            if not members:
                continue
            header = QLabel(f"<span style='color:{ROLE_COLORS[role]};font-weight:700;letter-spacing:1px'>"
                            f"{ROLE_TITLES[role].upper()}</span>")
            header.setContentsMargins(4, 6 if row else 0, 0, 2)
            self.grid.addWidget(header, row, 0, 1, GRID_COLS)
            row += 1
            for i, h in enumerate(members):
                hb = self.hero_buttons[h["slug"]]
                self.grid.addWidget(hb, row + i // GRID_COLS, i % GRID_COLS)
                hb.show()
            row += (len(members) + GRID_COLS - 1) // GRID_COLS

    # ---------- state ----------
    def _set_filter(self, key: str):
        self.role_filter = key
        self._layout_grid()

    def _set_suggest_role(self, key: str):
        self.suggest_role = key
        self.update_results()

    def _on_top(self, on: bool, show: bool = True):
        self.settings.data["overlay"] = on
        self.settings.save()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.setWindowOpacity(0.94 if on else 1.0)
        if show:
            self.show()

    # ---------- keyboard ----------
    def _on_search(self):
        self._layout_grid()
        self._draw_matches()

    def _draw_matches(self):
        while self.match_row.count():
            w = self.match_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        found = engine.match_heroes(self.heroes, self.search.text())[:6]
        self.match_box.setVisible(bool(found))
        for i, h in enumerate(found):
            b = QToolButton()
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setIconSize(QSize(34, 34))
            b.setIcon(QIcon(self.pix(h["slug"], 34)))
            b.setText(h["name"] + ("  ⏎" if i == 0 else ""))
            b.setStyleSheet("QToolButton{background:%s;border:none;border-radius:8px;padding:2px 8px 2px 2px;}"
                            % ("#2b313c" if i == 0 else "transparent"))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=h["slug"]: self._pick_typed(s))
            self.match_row.addWidget(b)

    def _pick_typed(self, slug: str):
        self.search.clear()
        self.toggle(slug)
        self.search.setFocus()

    def eventFilter(self, obj, event):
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
            found = engine.match_heroes(self.heroes, self.search.text())
            if found:
                self._pick_typed(found[0]["slug"])
            return True
        if key == Qt.Key_Escape:
            if self.search.text():
                self.search.clear()
            elif self.selected:
                self.selected = None
                self.redraw()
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
        if on:
            self.grid_card.setMaximumWidth(460)
            self.resize(940, 640)
        else:
            self.grid_card.setMaximumWidth(16777215)
            self.resize(1340, 840)

    def toggle_visible(self):
        """F12: hide if showing, otherwise bring the window up on top of the game."""
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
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

    def toggle(self, slug: str):
        if self.selected:
            self.swap(slug)
            return
        current = self.picks[self.step]
        if slug in current:
            current.remove(slug)
        else:
            # A banned hero can't be on either team; both teams can have the same hero.
            others = ("ally", "enemy") if self.step == "ban" else ("ban",)
            for k in others:
                if slug in self.picks[k]:
                    self.picks[k].remove(slug)
            if len(current) >= STEP[self.step][2]:
                # Full team: a new hero most likely replaces someone of the same role.
                same = [i for i, s in enumerate(current) if self.by_slug[s]["role"] == self.by_slug[slug]["role"]]
                current.pop(same[-1] if same and self.step != "ban" else 0)
            current.append(slug)
            if len(current) == STEP[self.step][2] and self.step in NEXT_STEP:
                self.step = NEXT_STEP[self.step]
        self.redraw()

    def remove(self, key: str, slug: str):
        if slug in self.picks[key]:
            self.picks[key].remove(slug)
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
            team.pop(index)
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

    def new_match(self):
        for v in self.picks.values():
            v.clear()
        self.step = "ban"
        self.selected = None
        self.redraw()

    # ---------- drawing ----------
    def redraw(self):
        for i, (key, title, color, n) in enumerate(STEPS, 1):
            b = self.step_buttons[key]
            count = len(self.picks[key])
            b.setText(f"{i}.  {title}      {count} / {n}")
            if key == self.step:
                b.setStyleSheet(f"background:{color}; color:#0f1115; border-color:{color}; font-weight:700;")
            else:
                b.setStyleSheet(f"border-left: 4px solid {color};")
        title, color, _n = STEP[self.step]
        self.hint.setText(f"Click heroes to add to <span style='color:{color};font-weight:600'>{title}</span>"
                          " · click again to remove · right-click ★ your heroes")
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
                btn.setIconSize(QSize(46, 46))
                btn.setFixedSize(52, 52)
                btn.setStyleSheet("QToolButton{background:#1f232b;border:1px dashed #2d333d;border-radius:9px;}")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _=False, k=key, i=i: self.select_slot(k, i))
                if i < len(self.picks[key]):
                    slug = self.picks[key][i]
                    btn.setIcon(QIcon(decorate(self.pix(slug, 46), "ban" if key == "ban" else None)))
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
            b.setIconSize(QSize(44, 44))
            b.setFixedSize(58, 66)
            b.setIcon(QIcon(self.pix(slug, 44)))
            b.setText(f"{stats[slug]['banrate']:.0f}%")
            b.setToolTip(f"Ban {self.by_slug[slug]['name']} ({stats[slug]['banrate']:.1f}% ban rate)")
            b.setStyleSheet("QToolButton{background:transparent;border:none;color:#ff8a95;font-size:11px;}"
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
        res = engine.suggest(self.heroes, self.meta, self.picks["enemy"], self.picks["ban"], self.picks["ally"],
                             role=self.suggest_role, counter_weight=self.slider.value() / 10, top=5,
                             pool=self.settings.pool, only_pool=self.only_pool.isChecked())
        for i, s in enumerate(res):
            self.results.addWidget(self._result_card(i, s))

    def _result_card(self, i: int, s: engine.Suggestion) -> QWidget:
        w = QFrame()
        w.setObjectName("best" if i == 0 else "pick")
        w.setStyleSheet("#best{background:#1f2a3a;border:1px solid #3d8bfd;border-radius:10px;}"
                        "#pick{background:#1d2129;border-radius:10px;}")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 8, 10, 8)
        img = QLabel()
        img.setPixmap(decorate(self.pix(s.slug, 60 if i == 0 else 46), None, s.slug in self.settings.pool))
        lay.addWidget(img)
        col = QVBoxLayout()
        col.setSpacing(2)
        st = (self.meta.get("heroes") or {}).get(s.slug, {})
        tier = st.get("tier", "?")
        tc = TIER_COLORS.get(tier, "#a0a4ab")
        name = QLabel(f"<span style='font-size:{16 if i == 0 else 13}px;font-weight:700'>{i + 1}. {s.name}</span>"
                      f"&nbsp;&nbsp;<span style='background:{tc};color:#0f1115;font-weight:700'>&nbsp;{tier}&nbsp;"
                      "</span>"
                      + (f"&nbsp;&nbsp;<span style='color:#8a8f98'>{st['winrate']:.1f}% WR</span>" if st else ""))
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

    # ---------- profile & pool ----------
    def toggle_pool(self, slug: str):
        self.settings.toggle_pool(slug)
        self.redraw()

    def ask_profile(self):
        current = self.settings.data.get("uid", "")
        text, ok = QInputDialog.getText(
            self, "Link rivalsdata profile",
            "Paste your rivalsdata.com profile link or your UID.\nLeave empty to unlink.", text=current)
        if not ok:
            return
        if not text.strip():
            self.settings.data.pop("uid", None)
            self.settings.data.pop("profile", None)
            self.settings.save()
            self._show_profile(None)
            return
        uid = profile.parse_uid(text)
        if not uid:
            self.profile_btn.setText("Not a valid link or UID")
            return
        self.settings.data["uid"] = uid
        self.settings.save()
        self.refresh_profile()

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
            self.profile_btn.setText("Couldn't load profile" if error else "Link rivalsdata profile")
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
        self.status.setText("Updating meta…")

        def job():
            meta, msg = scraper.get_meta(self.dir / "meta_cache.json", self.snapshot, force=force)
            self.bus.meta_ready.emit(meta, msg)

        self.pool.submit(job)

    def _meta_ready(self, meta: dict, msg: str):
        self.meta = meta
        self.status.setText(msg)
        self.update_results()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    w = Window()
    w._on_top(w.overlay.isChecked(), show=False)
    w.show()
    from .hotkey import GlobalHotkey
    hk = GlobalHotkey("F12", w.toggle_visible, app)
    code = app.exec()
    hk.unregister()
    sys.exit(code)


if __name__ == "__main__":
    main()
