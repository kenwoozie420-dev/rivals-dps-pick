import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QRect

from rivals_pick import scoreboard
from rivals_pick.portraits import BUNDLED

app = QApplication.instance() or QApplication([])

ALLY = ["storm", "hela", "magik", "thor", "mantis", "luna-snow"]
ENEMY = ["spider-man", "psylocke", "venom", "groot", "rocket-raccoon", "invisible-woman"]


def _layout():
    col = lambda x: [(x, 0.2 + i * 0.1, 0.03, 0.053) for i in range(6)]
    return scoreboard.Layout(col(0.1), col(0.6), me=0)


def _portraits():
    return {p.stem: QImage(str(p)) for p in BUNDLED.glob("*.png")}


def _scene(layout):
    img = QImage(1920, 1080, QImage.Format_RGB32)
    img.fill(QColor("#101318"))
    p = QPainter(img)
    pics = _portraits()
    for team, rects in ((ALLY, layout.allies), (ENEMY, layout.enemies)):
        for slug, (x, y, w, h) in zip(team, rects):
            p.drawImage(QRect(round(x * 1920), round(y * 1080), round(w * 1920), round(h * 1080)), pics[slug])
    p.end()
    return img


def test_reads_both_teams_from_a_scoreboard_image(tmp_path):
    layout = _layout()
    layout.save(tmp_path / "l.json")
    layout = scoreboard.Layout.load(tmp_path / "l.json")
    r = scoreboard.read(_scene(layout), layout, scoreboard.Matcher(_portraits()))
    assert r.me == "storm"
    assert r.allies == ALLY[1:]
    assert r.enemies == ENEMY


def test_empty_slots_are_skipped():
    layout = _layout()
    img = QImage(1920, 1080, QImage.Format_RGB32)
    img.fill(QColor("#101318"))
    r = scoreboard.read(img, layout, scoreboard.Matcher(_portraits()))
    assert r.found == 0


def test_tab_watcher_fires_only_when_held_in_game():
    shots = []
    w = scoreboard.TabWatcher(shots.append, grab=lambda: QImage(), in_game=lambda: True)
    w.feed(True, 0.0)
    w.feed(True, 0.2)
    assert shots == []
    w.feed(True, 0.4)
    assert len(shots) == 1
    w.feed(True, 1.0)
    assert len(shots) == 1  # no repeat before REPEAT_MS
    w.feed(True, 2.5)
    assert len(shots) == 2
    w.feed(False, 2.6)
    w.in_game = lambda: False
    w.feed(True, 3.0)
    w.feed(True, 4.0)
    assert len(shots) == 2


def test_save_capture_keeps_last_five(tmp_path):
    img = QImage(10, 10, QImage.Format_RGB32)
    for i in range(7):
        p = scoreboard.save_capture(tmp_path, img)
        p.rename(tmp_path / f"tab-{i:02d}.png")
    scoreboard.save_capture(tmp_path, img)
    assert len(list(tmp_path.glob("tab-*.png"))) == 5
