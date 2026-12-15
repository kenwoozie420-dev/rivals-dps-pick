"""Settings screen: slides over the main window, categories on the left, content on the right."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import __version__, hotkey, profile, updater
from .scoreboard import EMPTY, HIDDEN

PAGES = ["Display", "Show/hide key", "Tab scoreboard", "Profile", "Hero pool", "My stats", "Meta data", "Updates", "About"]

QSS = """
#settings { background: #0d0f13; }
#settings QListWidget { background: #15181e; border: 1px solid #21252d; border-radius: 12px; padding: 6px;
                        outline: none; }
#settings QListWidget::item { padding: 9px 12px; border-radius: 8px; color: #b9bec7; }
#settings QListWidget::item:hover { background: #1d2128; }
#settings QListWidget::item:selected { background: #ff7a45; color: #0d0f13; font-weight: 700; }
#settings #page { background: #15181e; border: 1px solid #21252d; border-radius: 12px; }
#settings #h1 { font-size: 17px; font-weight: 700; }
#settings #sub { color: #8a8f98; }
#settings QCheckBox { spacing: 8px; padding: 4px 0; }
#settings QComboBox, #settings QPlainTextEdit { background: #1d2128; border: 1px solid #2a2f38; border-radius: 8px;
                                                padding: 6px 8px; }
"""


class PasteBox(QPlainTextEdit):
    """Plain text box that also keeps the HTML of what was pasted (hero icons only exist there)."""

    def __init__(self):
        super().__init__()
        self.html = ""

    def insertFromMimeData(self, source):
        if source.hasHtml():
            self.html += source.html()
        super().insertFromMimeData(source)


def _page(title: str, sub: str = "") -> tuple[QWidget, QVBoxLayout]:
    inner = QWidget()
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(10)
    lay.addWidget(QLabel(title, objectName="h1"))
    if sub:
        lay.addWidget(QLabel(sub, objectName="sub", wordWrap=True, textFormat=Qt.RichText))
    scroll = QScrollArea(objectName="page")
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    return scroll, lay


class SettingsPanel(QFrame):
    def __init__(self, win, parent: QWidget):
        super().__init__(parent, objectName="settings")
        self.w = win
        self.setStyleSheet(QSS)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(10)
        head = QHBoxLayout()
        back = QPushButton("←  Back", objectName="ghost")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self.close_panel)
        head.addWidget(back)
        head.addWidget(QLabel("Settings", objectName="title"))
        head.addStretch(1)
        head.addWidget(QLabel(f"v{__version__}", objectName="muted"))
        outer.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(10)
        self.nav = QListWidget()
        self.nav.setFixedWidth(170)
        self.nav.setCursor(Qt.PointingHandCursor)
        for p in PAGES:
            self.nav.addItem(QListWidgetItem(p))
        body.addWidget(self.nav)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)
        for build in (self._display, self._hotkey, self._tab, self._profile, self._pool, self._stats, self._meta,
                      self._updates, self._about):
            self.stack.addWidget(build())
        self.nav.currentRowChanged.connect(self._go)
        self.nav.setCurrentRow(0)
        self.hide()

    # ---------- open / close ----------
    def open(self, page: str = "Display"):
        self.setGeometry(self.parentWidget().rect())
        self.nav.setCurrentRow(PAGES.index(page))
        self._go(PAGES.index(page))
        self.show()
        self.raise_()
        self.nav.setFocus()

    def close_panel(self):
        self.hide()
        self.w.search.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_panel()
        else:
            super().keyPressEvent(e)

    def _go(self, row: int):
        self.stack.setCurrentIndex(row)
        name = PAGES[row]
        if name == "My stats":
            self.refresh_stats()
        elif name == "Profile":
            self.refresh_profile()
        elif name == "Hero pool":
            self.refresh_pool()
        elif name == "Tab scoreboard":
            self.refresh_teach()
            self._diag()
            known = len({s for s, _ in self.w.matcher.refs})
            self.tab_status.setText(f"Ready: hold Tab in a match. Knows {known} heroes so far."
                                    if self.w.scoreboard_layout() else
                                    "Not set up yet for the scoreboard layout. Turn on Save Tab screenshots "
                                    "and send one to the developer.")
        elif name == "Meta data":
            self.meta_label.setText(self.w.status.toolTip() or "")

    # ---------- pages ----------
    def _bind(self, lay: QVBoxLayout, action, hint: str):
        c = QCheckBox(action.text())
        c.setChecked(action.isChecked())
        c.toggled.connect(action.setChecked)
        action.toggled.connect(lambda on: (c.blockSignals(True), c.setChecked(on), c.blockSignals(False)))
        lay.addWidget(c)
        lay.addWidget(QLabel(hint, objectName="sub", wordWrap=True))
        return c

    def _display(self):
        page, lay = _page("Display", "How the app sits on top of the game.")
        w = self.w
        self._bind(lay, w.overlay, "Keeps the window above the game, slightly see-through.")
        self._bind(lay, w.compact, "Hides the hero portrait grid for a smaller window. Type names instead.")
        self._bind(lay, w.mini_action, "A small bar with only the top 3 picks. Drag it anywhere, "
                                       "double-click it to open the full app.")
        self._bind(lay, w.only_pool, "Best picks show only heroes you starred (★) in Hero pool.")
        lay.addStretch(1)
        return page

    def _hotkey(self):
        page, lay = _page("Show/hide key", "One key brings the app up over the game and hides it again. "
                                           "Pick a key the game and Steam don't use.")
        self.key_box = QComboBox()
        self.key_box.addItems(hotkey.CHOICES)
        self.key_box.setCurrentText(self.w.hotkey_name)
        self.key_box.currentTextChanged.connect(self.w.set_hotkey)
        self.key_box.setFixedWidth(180)
        lay.addWidget(self.key_box)
        lay.addStretch(1)
        return page

    def _tab(self):
        page, lay = _page(
            "Tab scoreboard",
            "Fills both teams by itself every time you hold <b>Tab</b> in a match, so swaps show up without typing."
            "<br><br>How: while Tab is held in Marvel Rivals, the app takes a normal screenshot of your monitor "
            "and compares the 12 portraits with the ones you taught it. It never reads the game's memory, files "
            "or network, and never sends keys to the game."
            "<br><br><span style='color:#ffd23f'><b>Risk:</b> NetEase hasn't said whether automatic screen "
            "reading is allowed. It's off by default; turning it on is your call and your account.</span>"
            "<br><br>Works with Borderless / Windowed mode. Exclusive fullscreen can give black screenshots.")
        w = self.w
        self.tab_check = QCheckBox("Read the Tab scoreboard automatically")
        self.tab_check.setChecked(w.settings.data.get("tab_read", False))
        self.tab_check.toggled.connect(w.set_tab_read)
        lay.addWidget(self.tab_check)
        save = QCheckBox("Save Tab screenshots (last 5, to set it up or report a wrong read)")
        save.setChecked(w.settings.data.get("tab_save", False))
        save.toggled.connect(lambda on: (w.settings.data.__setitem__("tab_save", on), w.settings.save()))
        lay.addWidget(save)
        self.tab_status = QLabel(objectName="sub", wordWrap=True)
        lay.addWidget(self.tab_status)
        self.tab_diag = QLabel(objectName="sub", wordWrap=True)
        lay.addWidget(self.tab_diag)
        test = QPushButton("Test: screenshot in 5 seconds")
        test.setToolTip("Press it, switch to the game and hold Tab: the app takes one screenshot after 5 seconds.")
        test.clicked.connect(self._test_capture)
        lay.addWidget(test, 0, Qt.AlignLeft)
        lay.addWidget(QLabel("<b>Teach it the portraits</b>", textFormat=Qt.RichText))
        lay.addWidget(QLabel(
            "The scoreboard uses different art than the app, so it learns from you: "
            "hold Tab in a match, come back here and pick the hero next to each portrait it doesn't know "
            "(yellow = a guess, check it). Dead heroes with a countdown are recognised too. "
            "Once per hero is enough.", objectName="sub", wordWrap=True))
        icons = QHBoxLayout()
        ob = QPushButton("Open icons folder")
        ob.setToolTip("Put scoreboard portraits here, named Hela.png, Hela-Lord.png, Hela-Champion.gif …")
        ob.clicked.connect(lambda: ((self.w.dir / "scoreboard_icons").mkdir(exist_ok=True),
                                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.w.dir / "scoreboard_icons")))))
        dl = QPushButton("Download hero icons", objectName="accent")
        dl.setToolTip("Saves the in-game hero avatars listed on rivalskins.com into the icons folder on this "
                      "computer, so most heroes are known without teaching.")
        dl.clicked.connect(lambda: (self.tab_status.setText("Downloading hero icons…"), self.w.download_icons()))
        icons.addWidget(dl)
        rl = QPushButton("Reload icons")
        rl.clicked.connect(self._reload_icons)
        icons.addWidget(ob)
        icons.addWidget(rl)
        icons.addStretch(1)
        lay.addLayout(icons)
        self.teach_box = QWidget()
        self.teach_grid = QGridLayout(self.teach_box)
        self.teach_grid.setContentsMargins(0, 0, 0, 0)
        self.teach_grid.setHorizontalSpacing(8)
        lay.addWidget(self.teach_box)
        self.teach_btn = QPushButton("Save and learn", objectName="accent")
        self.teach_btn.clicked.connect(self._teach)
        lay.addWidget(self.teach_btn, 0, Qt.AlignLeft)
        self.teach_combos: list[QComboBox] = []
        op = QPushButton("Open screenshots folder")
        op.clicked.connect(lambda: ((w.dir / "tab_captures").mkdir(exist_ok=True),
                                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(w.dir / "tab_captures")))))
        lay.addWidget(op, 0, Qt.AlignLeft)
        lay.addStretch(1)
        return page

    def _test_capture(self):
        from PySide6.QtCore import QTimer
        from .scoreboard import grab_screen
        self.tab_diag.setText("Switch to the game and hold Tab now…")
        QTimer.singleShot(5000, lambda: (self.w.on_scoreboard(grab_screen(), test=True), self.refresh_teach(),
                                         self._diag()))

    def _diag(self):
        w = self.w
        lines = [f"<b>Last Tab:</b> {w.tab_watcher.status}"]
        r = w.last_reading
        if r is not None:
            img = w.last_capture
            lines.append(f"<b>Last read:</b> {img.width()}x{img.height()} screenshot  ·  {r.found} recognised  ·  "
                         f"{r.unknown} to teach  ·  {r.hidden} hidden (?)")
            if w.capture_blank:
                lines.append("<span style='color:#ff8a95'>The screenshot is black: use Borderless mode.</span>")
        self.tab_diag.setText("<br>".join(lines))

    def icons_downloaded(self, msg: str):
        self._reload_icons()
        self.tab_status.setText(msg + " " + self.tab_status.text())

    def _reload_icons(self):
        self.w._matcher = None
        m = self.w.matcher
        heroes = len({s for s, _ in m.refs})
        bad = self.w.icon_files_bad
        self.tab_status.setText(f"Knows {heroes} heroes ({len(m.refs)} portraits)."
                                + (f" Not recognised: {', '.join(bad[:8])}" if bad else ""))
        if self.w.last_capture is not None:
            self.w.on_scoreboard(self.w.last_capture)

    def refresh_teach(self):
        while self.teach_grid.count():
            self.teach_grid.takeAt(0).widget().deleteLater()
        self.teach_combos = []
        r = self.w.last_reading
        if r is None:
            self.teach_grid.addWidget(QLabel("No Tab read yet. Turn it on above, hold Tab in a match, then "
                                             "come back here.", objectName="sub", wordWrap=True), 0, 0)
            self.teach_btn.setEnabled(False)
            return
        heroes = sorted(self.w.heroes, key=lambda h: h["name"])
        for n, slot in enumerate(r.slots):
            col = 0 if slot.side == "ally" else 3
            if n in (0, 6):
                self.teach_grid.addWidget(QLabel("<b>Your team</b>" if col == 0 else "<b>Enemy team</b>",
                                                 textFormat=Qt.RichText), 0, col, 1, 2)
            pic = QLabel()
            pic.setPixmap(QPixmap.fromImage(slot.image).scaled(40, 35, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            box = QComboBox()
            box.addItem("— not sure —", None)
            box.addItem("Hidden (?)", HIDDEN)
            box.addItem("Empty row", EMPTY)
            for h in heroes:
                box.addItem(h["name"], h["slug"])
            if slot.slug == EMPTY:
                pic.setEnabled(False)
            guess = slot.slug or self.w.matcher.guess(slot.sig)
            box.setCurrentIndex(max(0, box.findData(guess)) if guess else 0)
            if guess and not slot.slug:
                box.setToolTip("A guess from the app's icons: check it before saving")
                box.setStyleSheet("color:#ffd23f;")
            names = self.w.tab_names.get(slot.side, [])
            if slot.index < len(names) and names[slot.index]:
                pic.setToolTip(names[slot.index])
                box.setToolTip(names[slot.index])
            self.teach_grid.addWidget(pic, slot.index + 1, col)
            self.teach_grid.addWidget(box, slot.index + 1, col + 1)
            self.teach_combos.append(box)
        self.teach_grid.setColumnMinimumWidth(2, 16)
        self.teach_btn.setEnabled(True)

    def _teach(self):
        n = self.w.teach([b.currentData() for b in self.teach_combos])
        self.refresh_teach()
        self.tab_status.setText(f"Learned {n} new portrait{'s' if n != 1 else ''}. The teams were filled again.")
        self._diag()

    def _profile(self):
        page, lay = _page("Profile", "Your rivalsdata.com profile: shown in the header.")
        self.profile_label = QLabel(objectName="sub", wordWrap=True)
        lay.addWidget(self.profile_label)
        self.uid_edit = QLineEdit()
        self.uid_edit.setPlaceholderText("Profile link or UID, e.g. https://rivalsdata.com/player/1385614776")
        lay.addWidget(self.uid_edit)
        row = QHBoxLayout()
        for text, fn in (("Save", self._save_uid), ("Unlink", lambda: self._save_uid(clear=True)),
                         ("Open in browser", self._open_profile)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def refresh_profile(self):
        d = self.w.settings.data
        self.uid_edit.setText(d.get("uid", ""))
        self.profile_label.setText(self.w.profile_btn.text() if d.get("uid") else "No profile linked.")

    def _save_uid(self, clear: bool = False):
        msg = self.w.set_profile("" if clear else self.uid_edit.text())
        self.profile_label.setText(msg)

    def _open_profile(self):
        uid = self.w.settings.data.get("uid")
        if uid:
            QDesktopServices.openUrl(QUrl(f"https://rivalsdata.com/player/{uid}"))

    def _pool(self):
        page, lay = _page(
            "Hero pool",
            "Heroes you play get a ★ and a boost. Right-click a portrait to add or remove one, or import them "
            "from your rivalsdata profile:<br>1. <b>Open my profile</b> and wait for the page to load.<br>"
            "2. Press <b>Ctrl+A</b>, then <b>Ctrl+C</b>.<br>3. Paste below with <b>Ctrl+V</b> and press "
            "<b>Detect heroes</b>. Your W-L per hero is imported too.")
        self.pool_label = QLabel(objectName="sub", wordWrap=True)
        lay.addWidget(self.pool_label)
        row = QHBoxLayout()
        op = QPushButton("Open my profile")
        op.clicked.connect(self._open_profile)
        clear = QPushButton("Clear pool")
        clear.clicked.connect(lambda: (self.w.apply_pool([], replace=True), self.refresh_pool()))
        row.addWidget(op)
        row.addWidget(clear)
        row.addStretch(1)
        lay.addLayout(row)
        self.paste = PasteBox()
        self.paste.setPlaceholderText("Paste the profile page here (Ctrl+V)")
        self.paste.setFixedHeight(90)
        lay.addWidget(self.paste)
        det = QPushButton("Detect heroes", objectName="accent")
        det.clicked.connect(self.detect)
        lay.addWidget(det)
        self.cands = QWidget()
        self.cands_lay = QVBoxLayout(self.cands)
        self.cands_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.cands)
        self.checks: list[tuple[QCheckBox, str]] = []
        row = QHBoxLayout()
        self.apply_btns = []
        for label, replace in (("Replace my pool", True), ("Add to my pool", False)):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, r=replace: self._apply(r))
            b.setEnabled(False)
            row.addWidget(b)
            self.apply_btns.append(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def refresh_pool(self):
        names = [self.w.by_slug[s]["name"] for s in self.w.settings.pool if s in self.w.by_slug]
        self.pool_label.setText(f"<b>Your pool ({len(names)}):</b> {', '.join(names) or 'empty'}")

    def detect(self):
        while self.cands_lay.count():
            self.cands_lay.takeAt(0).widget().deleteLater()
        self.checks.clear()
        cands = self.w.pool_candidates(self.paste.toPlainText(), self.paste.html)
        if not cands:
            self.cands_lay.addWidget(QLabel(
                "No heroes found. Copy the whole page after it finishes loading and paste again.",
                objectName="sub", wordWrap=True))
        for i, (slug, why) in enumerate(cands):
            c = QCheckBox(f"{self.w.by_slug[slug]['name']}  ·  {why}")
            c.setChecked(i < 6 or "logged" in why)
            self.cands_lay.addWidget(c)
            self.checks.append((c, slug))
        for b in self.apply_btns:
            b.setEnabled(bool(cands))

    def _apply(self, replace: bool):
        self.w.apply_pool([s for c, s in self.checks if c.isChecked()], replace)
        self.paste.clear()
        self.paste.html = ""
        self.refresh_pool()

    def _stats(self):
        page, lay = _page("My stats", "After a match, press Won or Lost (in the app, or right-click the top overlay). "
                                      "A match you leave without a result is saved anyway when a new one starts: "
                                      "set its result below. After 3+ games on a hero, your record nudges its score.")
        self.stats_label = QLabel(textFormat=Qt.RichText, wordWrap=True)
        lay.addWidget(self.stats_label)
        lay.addWidget(QLabel("<b>Last matches</b>", textFormat=Qt.RichText))
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(4)
        lay.addLayout(self.recent_box)
        self.reset_btn = QPushButton("Reset stats")
        self.reset_btn.clicked.connect(lambda: self.w.reset_stats() and self.refresh_stats())
        lay.addWidget(self.reset_btn, 0, Qt.AlignLeft)
        lay.addStretch(1)
        return page

    def refresh_stats(self):
        w = self.w
        s = w.history.summary()
        total = s["wins"] + s["losses"]
        pct = lambda a, b: f"{100 * a / (a + b):.0f}%" if a + b else "–"
        name = lambda slug: w.by_slug.get(slug, {"name": slug})["name"]

        def table(title, rows):
            if not rows:
                return ""
            body = "".join(f"<tr><td>{k}</td><td>&nbsp;&nbsp;{a}W {b}L</td><td>&nbsp;&nbsp;{pct(a, b)}</td></tr>"
                           for k, (a, b) in rows)
            return f"<p><b>{title}</b></p><table cellpadding=2>{body}</table>"

        prof = w.settings.data.get("profile_records", {})
        combined = sorted(((name(k), v[1:]) for k, v in w._personal().items()), key=lambda kv: -sum(kv[1]))
        html = [f"<p>Logged here: <b>{total}</b> matches · {s['wins']}W {s['losses']}L · "
                f"{pct(s['wins'], s['losses'])}</p>"]
        html.append(table("Per hero (profile + logged)", combined[:20]))
        html.append(table("Against enemy comps", s["styles"][:10]))
        html.append(table("Per map / mode", s["maps"][:12]))
        if s["unknown"]:
            html.append(f"<p style='color:#ffb020'>{s['unknown']} saved matches have no result yet.</p>")
        if prof:
            html.append(table("Imported from your rivalsdata profile",
                              sorted(((name(k), v) for k, v in prof.items()), key=lambda kv: -sum(kv[1]))))
        self.stats_label.setText("".join(html))
        self.reset_btn.setEnabled(bool(total or prof or w.history.matches))
        self._draw_recent_matches()

    def _draw_recent_matches(self):
        import time as _t
        w = self.w
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        name = lambda slug: w.by_slug.get(slug, {"name": slug})["name"]
        rows = w.history.recent(10)
        if not rows:
            self.recent_box.addWidget(QLabel("No matches yet.", objectName="sub"))
        for i, m in rows:
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            when = _t.strftime("%d %b %H:%M", _t.localtime(m.get("t", 0)))
            where = m.get("map") or (m.get("mode") or "").capitalize()
            res = {True: "<span style='color:#7be3a6'>W</span>", False: "<span style='color:#ff8a95'>L</span>",
                   None: "<span style='color:#ffb020'>?</span>"}[m.get("won")]
            text = (f"<b>{res}</b>&nbsp; {when}" + (f" · {where}" if where else "")
                    + (f" · played <b>{name(m['played'])}</b>" if m.get("played") else "")
                    + f"<br><span style='color:#8a8f98'>vs {', '.join(name(x) for x in m.get('enemies', []))}</span>")
            hl.addWidget(QLabel(text, textFormat=Qt.RichText, wordWrap=True), 1)
            for label, val in (("W", True), ("L", False)):
                b = QPushButton(label)
                b.setFixedWidth(30)
                b.setCheckable(True)
                b.setChecked(m.get("won") is val)
                b.setToolTip("Set the result of this match")
                b.clicked.connect(lambda _=False, i=i, val=val: self._set_result(i, val))
                hl.addWidget(b)
            self.recent_box.addWidget(row)

    def _set_result(self, index: int, won: bool):
        m = self.w.history.matches[index]
        self.w.history.set_result(index, None if m.get("won") is won else won)
        self.w.update_results()
        self.refresh_stats()

    def _meta(self):
        page, lay = _page("Meta data", "Win, pick and ban rates come from rivalsdata.com. While the app runs it checks every hour and downloads "
                                       "new numbers every 6 hours, so a patch shows up the same day; tier changes are "
                                       "shown on the overlay. "
                                       "If the site can't be reached, the last saved data is used.")
        self.meta_label = QLabel(objectName="sub", wordWrap=True)
        lay.addWidget(self.meta_label)
        row = QHBoxLayout()
        r = QPushButton("Refresh meta now")
        r.clicked.connect(lambda: (self.w.refresh_meta(force=True), self.meta_label.setText("Updating…")))
        f = QPushButton("Open data folder")
        f.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.w.dir))))
        row.addWidget(r)
        row.addWidget(f)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def _updates(self):
        page, lay = _page("Updates", f"You have version {__version__} ({updater.BUILD_SHA[:7]}). When a new one is out, "
                                     "an <b>⬆ Update</b> button appears in the header.")
        self.update_label = QLabel(objectName="sub", wordWrap=True)
        lay.addWidget(self.update_label)
        b = QPushButton("Check for updates")
        b.clicked.connect(lambda: (self.update_label.setText("Checking…"), self.w.check_updates(silent=False)))
        lay.addWidget(b, 0, Qt.AlignLeft)
        lay.addStretch(1)
        return page

    def _about(self):
        page, lay = _page("About", "Rivals DPS Pick suggests heroes against the enemy comp from public meta stats. "
                                   "Teams are typed or clicked by you, or read from your screen when you turn on Tab "
                                   "scoreboard reading. It never reads the game's memory, files or network.<br><br>Data: rivalsdata.com. Not affiliated with NetEase or Marvel.")
        lay.addStretch(1)
        return page

    def show_update_result(self, text: str):
        self.update_label.setText(text)
        if not self.isVisible():
            QMessageBox.information(self.w, "App updates", text)
