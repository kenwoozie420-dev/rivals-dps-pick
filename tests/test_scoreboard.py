import pytest
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from rivals_pick import scoreboard
from rivals_pick.data_store import PACKAGE_DATA
from rivals_pick.portraits import BUNDLED

app = QApplication.instance() or QApplication([])

ALLY = ["storm", "hela", "magik", "thor", "mantis", "luna-snow"]
ENEMY = ["spider-man", "psylocke", "venom", "groot", "rocket-raccoon", "invisible-woman"]
LAYOUT = scoreboard.Layout.load(PACKAGE_DATA / "scoreboard_layout.json")


def _pics():
    return {p.stem: QImage(str(p)) for p in BUNDLED.glob("*.png")}


def _scene(width, height, ally=ALLY, enemy=ENEMY, me=1, hidden_enemy=False):
    """Fake scoreboard: portraits drawn where the layout expects them, yellow badge on your row."""
    img = QImage(width, height, QImage.Format_RGB32)
    img.fill(QColor("#1c2433"))
    p = QPainter(img)
    pics = _pics()
    for team, rects in ((ally, LAYOUT.allies), (enemy, LAYOUT.enemies)):
        for slug, r in zip(team, rects):
            p.drawImage(scoreboard.to_pixels(img, r), pics[slug])
    if me is not None:
        p.fillRect(scoreboard.to_pixels(img, LAYOUT.me_probe, me * LAYOUT.row_pitch), QColor("#e8c840"))
    p.end()
    return img


def test_bundled_layout_is_sane():
    assert len(LAYOUT.allies) == len(LAYOUT.enemies) == 6
    assert LAYOUT.hidden and LAYOUT.me_probe and LAYOUT.row_pitch > 0
    assert LAYOUT.allies[0][0] < 0 < LAYOUT.enemies[0][0]  # left / right of center


def test_learns_once_then_reads_at_any_resolution(tmp_path):
    m = scoreboard.Matcher([], LAYOUT.hidden)
    first = scoreboard.read(_scene(1728, 1080), LAYOUT, m)
    assert first.found == 0 and first.unknown == 12
    for slot, slug in zip(first.slots, ALLY + ENEMY):
        assert m.learn(slug, slot.sig)
    assert not m.learn("storm", first.slots[0].sig)  # same look: nothing new
    m.save(tmp_path / "refs.json")
    m2 = scoreboard.Matcher(scoreboard.Matcher.load_refs(tmp_path / "refs.json"), LAYOUT.hidden)
    r = scoreboard.read(_scene(1920, 1080), LAYOUT, m2)
    assert r.me == "hela"
    assert r.allies == ["storm", "magik", "thor", "mantis", "luna-snow"]
    assert r.enemies == ENEMY


def test_empty_slots_are_skipped():
    img = QImage(1728, 1080, QImage.Format_RGB32)
    img.fill(QColor("#101318"))
    r = scoreboard.read(img, LAYOUT, scoreboard.Matcher([], LAYOUT.hidden))
    assert r.found == 0 and r.me is None


def test_tab_watcher_fires_only_when_held_in_game():
    shots = []
    w = scoreboard.TabWatcher(shots.append, grab=lambda: QImage(), in_game=lambda: True)
    w.feed(True, 0.0)
    w.feed(True, 0.2)
    assert shots == []
    w.feed(True, 0.4)
    assert len(shots) == 1
    w.feed(True, 1.0)
    assert len(shots) == 1
    w.feed(True, 2.5)
    assert len(shots) == 2
    w.feed(False, 2.6)
    w.in_game = lambda: False
    w.feed(True, 3.0)
    w.feed(True, 4.0)
    assert len(shots) == 2
    w.feed(False, 4.1)
    # a quick tap (released before the scoreboard delay) still gets one shot
    w.in_game = lambda: True
    w.feed(True, 5.0)
    w.feed(False, 5.1)
    assert len(shots) == 2
    w.feed(False, 5.4)
    assert len(shots) == 3
    w.feed(False, 6.0)
    assert len(shots) == 3
    # Alt+Tab into the game: Tab went down while another window was in front, so no shot
    w.in_game = lambda: False
    w.feed(True, 7.0, alt=True)
    w.in_game = lambda: True
    w.feed(True, 7.5, alt=False)
    w.feed(True, 9.9)
    assert len(shots) == 3 and "outside the game" in w.status
    # holding Ctrl (crouch) in the game doesn't block a normal Tab
    w.feed(False, 9.95)
    w._state = lambda vk: 0x8000 if vk in (0x09, 0x11) else 0
    w._poll(9.96)
    w._poll(10.4)
    assert len(shots) == 4
    w._state = lambda vk: 0
    w._poll(10.5)
    shots.pop()
    w.feed(False, 10.0)
    w.feed(True, 11.0)
    w.feed(True, 11.4)
    assert len(shots) == 4


def test_save_capture_keeps_last_five(tmp_path):
    img = QImage(10, 10, QImage.Format_RGB32)
    for i in range(7):
        p = scoreboard.save_capture(tmp_path, img)
        p.rename(tmp_path / f"tab-{i:02d}.png")
    scoreboard.save_capture(tmp_path, img)
    assert len(list(tmp_path.glob("tab-*.png"))) == 5


def test_dead_hero_with_countdown_still_matches():
    from PySide6.QtGui import QFont
    from PySide6.QtCore import Qt
    m = scoreboard.Matcher([], LAYOUT.hidden)
    alive = _scene(1728, 1080)
    for slot, slug in zip(scoreboard.read(alive, LAYOUT, m).slots, ALLY + ENEMY):
        m.learn(slug, slot.sig)
    dead = _scene(1728, 1080)
    p = QPainter(dead)
    r = scoreboard.to_pixels(dead, LAYOUT.enemies[2])
    p.fillRect(r, QColor(0, 0, 0, 110))           # greyed out
    f = QFont()
    f.setPixelSize(int(r.height() * 0.45))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    # respawn countdown, where the game draws it: roughly x 30-65 %, y 20-75 % of the portrait
    box = QRect(r.x() + round(r.width() * 0.32), r.y() + round(r.height() * 0.25),
                round(r.width() * 0.3), round(r.height() * 0.45))
    p.drawText(box, Qt.AlignCenter, "7")
    p.end()
    assert scoreboard.read(dead, LAYOUT, m).enemies == ENEMY


def test_icon_files_named_by_hero(tmp_path):
    import json
    heroes = json.loads((PACKAGE_DATA / "heroes.json").read_text(encoding="utf-8"))["heroes"]
    f = scoreboard.hero_from_filename
    assert f("Hela", heroes) == ("hela", "normal")
    assert f("Hela-Lord", heroes) == ("hela", "lord")
    assert f("Hela-Champion", heroes) == ("hela", "champion")
    assert f("Star-Lord", heroes) == ("star-lord", "normal")
    assert f("Star-Lord-Lord", heroes) == ("star-lord", "lord")
    assert f("Cloak & Dagger-Champion", heroes) == ("cloak-dagger", "champion")
    assert f("Hulk", heroes)[0] == "bruce-banner" or f("Bruce Banner", heroes)[0] == "bruce-banner"
    assert f("Nobody", heroes)[0] is None
    pics = _pics()
    pics["storm"].save(str(tmp_path / "Storm-Lord.png"))
    pics["hela"].save(str(tmp_path / "Hela.png"))
    (tmp_path / "readme.txt").write_text("x")
    pics["hela"].save(str(tmp_path / "Someone.png"))
    refs, bad = scoreboard.load_icon_folder(tmp_path, heroes)
    assert sorted({s for s, _ in refs}) == ["hela", "storm"] and bad == ["Someone.png"]


def test_download_avatars_saves_once(tmp_path):
    png = bytes.fromhex("89504e470d0a1a0a") + b"rest"
    base = "https://rivalskins.com/wp-content/uploads/marvel-assets/ui/heroes/avatar/"
    page = (f'<img src="{base}hela_avatar.png"><img src="{base}hela_avatar.png">'
            f'<img src="{base}iron-fist_avatar.png">'
            '<img src="https://rivalskins.com/wp-content/uploads/marvel-assets/assets/lord-icons/Hela%20Deluxe%20Avatar.png">')
    calls = []

    def get(url):
        calls.append(url)
        return page.encode() if url == scoreboard.ICONS_PAGE else png

    assert scoreboard.download_avatars(tmp_path, get) == (3, 0)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Hela-Lord.png", "hela_avatar.png", "iron-fist_avatar.png"]
    assert scoreboard.download_avatars(tmp_path, get) == (0, 3)
    assert len(calls) == 5  # page, 3 icons, page


def test_avatar_file_names():
    import json
    heroes = json.loads((PACKAGE_DATA / "heroes.json").read_text(encoding="utf-8"))["heroes"]
    f = scoreboard.hero_from_filename
    assert f("iron-fist_avatar", heroes) == ("iron-fist", "normal")
    assert f("gorr-the-god-butcher_avatar", heroes)[0] == "gorr"
    assert f("cloak-and-dagger_avatar", heroes)[0] == "cloak-dagger"
    assert f("hulk_avatar", heroes)[0] == "bruce-banner"
    assert f("Hela-Lord", heroes) == ("hela", "lord")
    assert f("Hero Hulk-Lord", heroes) == ("bruce-banner", "lord")
    assert f("Cloak and Dagger-Lord", heroes) == ("cloak-dagger", "lord")


def test_name_rect_sits_right_of_portrait():
    layout = scoreboard.Layout.load(PACKAGE_DATA / "scoreboard_layout.json")
    x, y, w, h = scoreboard.name_rect(layout, "ally", 0)
    px, py, pw, ph = layout.allies[0]
    assert x > px + pw and py <= y <= py + ph and w > 0 and h > 0


def test_same_name_tolerates_ocr_slips():
    from rivals_pick import ocr
    assert ocr.same_name("sharpc1uster", "sharpcluster")
    assert ocr.same_name("Sharp Cluster", "sharpcluster")
    assert not ocr.same_name("", "sharpcluster")
    assert not ocr.same_name("someoneelse", "sharpcluster")


def test_badge_row_needs_one_clear_gold_row():
    assert scoreboard.badge_row([0.0, 0.54, 0.0, 0.0, 0.0, 0.0]) == 1
    assert scoreboard.badge_row([0.0, 0.0, 0.01, 0.0, 0.0, 0.0]) is None   # normal gameplay
    assert scoreboard.badge_row([0.5, 0.5, 0.0, 0.0, 0.0, 0.0]) is None    # yellow everywhere: not the board


def _badge_scene(row):
    layout = scoreboard.Layout.load(PACKAGE_DATA / "scoreboard_layout.json")
    img = QImage(1728, 1080, QImage.Format_RGB32)
    img.fill(QColor("#203050"))
    if row is not None:
        p = QPainter(img)
        p.fillRect(scoreboard.to_pixels(img, layout.me_probe, row * layout.row_pitch), QColor("#f0d030"))
        p.end()
    return layout, img


def test_screen_scan_reads_without_tab_key():
    layout, board = _badge_scene(2)
    _, game = _badge_scene(None)
    shown = [game]
    shots = []
    w = scoreboard.TabWatcher(shots.append, grab=lambda: shown[0], in_game=lambda: True,
                              layout=lambda: layout, peek=lambda _l: shown[0])
    w.tick(0.0)
    assert shots == []
    shown[0] = board
    w.tick(1.0)
    assert len(shots) == 1 and "scoreboard seen" in w.status
    w.tick(1.7)                      # still up, too soon to read again
    assert len(shots) == 1
    w.tick(3.1)                      # still up after REPEAT_MS: read again
    assert len(shots) == 2
    shown[0] = game
    w.tick(4.0)
    shown[0] = board
    w.tick(4.7)                      # shown again: read at once
    assert len(shots) == 3


def test_screen_scan_skips_when_game_not_in_front():
    layout, board = _badge_scene(0)
    shots = []
    w = scoreboard.TabWatcher(shots.append, grab=lambda: board, in_game=lambda: False,
                              layout=lambda: layout, peek=lambda _l: board)
    w.tick(1.0)
    assert shots == []


def test_real_screens_badge_check():
    layout = scoreboard.Layout.load(PACKAGE_DATA / "scoreboard_layout.json")
    for name, up in (("f2209adf-image.jpg", True), ("53a5f20b-20261215165428_1.jpg", True),
                     ("f65f6e7a-image.png", False)):
        path = "/mnt/user-data/uploads/" + name
        if not os.path.exists(path):
            pytest.skip("user screenshots not present")
        assert scoreboard.scoreboard_showing(QImage(path), layout) is up
