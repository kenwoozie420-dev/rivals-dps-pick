import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from rivals_pick import scraper, ui
    monkeypatch.setattr(scraper, "fetch_stats", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = ui.Window(fetch_portraits=False)
    yield w
    w.pool.shutdown(wait=True)
    w.close()


def test_flow_ban_team_enemy(window):
    w = window
    assert w.step == "ban"
    w.toggle("hela")
    w.set_step("ally")
    for s in ["dracula", "emma-frost", "invisible-woman", "rocket-raccoon", "psylocke"]:
        w.toggle(s)
    assert w.step == "enemy"  # auto-advances when your team is full
    w.toggle("hela")  # banned heroes can't be picked by either team
    assert "hela" in w.picks["ban"] and "hela" not in w.picks["enemy"]
    w.toggle("magik")
    w.toggle("magik")
    assert w.picks["enemy"] == []
    w.new_match()
    assert w.step == "ban" and all(not v for v in w.picks.values())


def test_suggestions_skip_bans_and_team(window):
    w = window
    w.toggle("star-lord")
    w.set_step("ally")
    w.toggle("spider-man")
    w.update_results()
    from rivals_pick import engine
    res = engine.suggest(w.heroes, w.meta, [], w.picks["ban"], w.picks["ally"])
    assert {"star-lord", "spider-man"}.isdisjoint({r.slug for r in res})
    assert w.results.count() == 5


def test_pool_star_and_profile(window, monkeypatch):
    from rivals_pick import profile
    w = window
    w.toggle_pool("storm")
    assert "storm" in w.settings.pool
    w.only_pool.setChecked(True)
    assert w.results.count() == 1
    monkeypatch.setattr(profile, "fetch_profile", lambda uid: {"name": "tester", "rank": "Gold 2", "winrate": 55,
                                                               "uid": uid})
    w._profile_ready(profile.fetch_profile("123456789"), "")
    assert w.profile_btn.text() == "tester  ·  Gold 2  ·  55% WR"
    w._profile_ready({}, "URLError")  # offline later: keeps the saved profile
    assert w.profile_btn.text().startswith("tester")


def test_bans_cap_at_six_then_advance(window):
    w = window
    for s in ["hela", "gambit", "phoenix", "devil-dinosaur", "psylocke", "emma-frost"]:
        w.toggle(s)
    assert len(w.picks["ban"]) == 6 and w.step == "ally"
    w.set_step("ban")
    w.toggle("star-lord")  # a 7th ban replaces the oldest
    assert len(w.picks["ban"]) == 6 and "hela" not in w.picks["ban"]


def test_toggle_visible_and_hotkey_noop_off_windows(window):
    from rivals_pick.hotkey import GlobalHotkey
    w = window
    w.show()
    w.toggle_visible()
    assert not w.isVisible()
    w.toggle_visible()
    assert w.isVisible()
    hk = GlobalHotkey(w.hotkey_name, w.toggle_visible)
    assert hk.key == "Insert"
    hk.press(True)   # key down hides
    assert not w.isVisible()
    hk.press(True)   # still held: no repeat
    assert not w.isVisible()
    hk.press(False)
    hk.press(True)   # pressed again: shows
    assert w.isVisible()
    hk.unregister()


def test_swap_enemy_slot(window):
    w = window
    w.set_step("enemy")
    for s in ["thor", "groot", "hela", "magik", "mantis", "luna-snow"]:
        w.toggle(s)
    w.select_slot("enemy", 2)  # enemy switched Hela -> Hawkeye
    w.toggle("hawkeye")
    assert w.picks["enemy"] == ["thor", "groot", "hawkeye", "magik", "mantis", "luna-snow"]
    assert w.selected is None


def test_full_team_replaces_same_role(window):
    w = window
    w.set_step("enemy")
    for s in ["thor", "groot", "hela", "magik", "mantis", "luna-snow"]:
        w.toggle(s)
    w.toggle("rocket-raccoon")  # a 7th, support: replaces the last support
    assert w.picks["enemy"] == ["thor", "groot", "hela", "magik", "mantis", "rocket-raccoon"]


def test_empty_slot_jumps_to_step_and_quick_ban(window):
    w = window
    w.select_slot("enemy", 0)
    assert w.step == "enemy"
    w._quick_ban("gambit")
    assert w.picks["ban"] == ["gambit"]


def test_role_hint(window):
    w = window
    w.set_step("ally")
    for s in ["groot", "hela", "magik", "storm", "mantis"]:
        w.toggle(s)
    assert not w.role_hint.isHidden() and w.role_hint.property("role") == "vanguard"
    assert "Tank or Support" in w.role_hint.text()
    w._take_hint()
    assert w.suggest_role == "vanguard" and w.role_hint.isHidden()


def test_keyboard_swap_flow(window):
    from PySide6.QtCore import Qt
    w = window
    w.set_step("enemy")
    for s in ["thor", "groot", "hela", "magik", "mantis", "luna-snow"]:
        w.toggle(s)
    assert w.handle_key(Qt.Key_3, Qt.NoModifier)       # enemy slot 3 (Hela)
    assert w.selected == ("enemy", 2)
    w.search.setText("hawk")
    assert w.match_row.count() >= 1
    w.handle_key(Qt.Key_Return, Qt.NoModifier)
    assert w.picks["enemy"][2] == "hawkeye" and w.search.text() == ""
    w.handle_key(Qt.Key_2, Qt.ControlModifier)        # your slot 2 is empty -> jump to Your team
    assert w.step == "ally" and w.selected is None
    w.search.setText("sl")
    w.handle_key(Qt.Key_Enter, Qt.NoModifier)
    assert w.picks["ally"] == ["star-lord"]


def test_escape_and_compact(window):
    from PySide6.QtCore import Qt
    w = window
    w.show()
    w.search.setText("x")
    w.handle_key(Qt.Key_Escape, Qt.NoModifier)
    assert w.search.text() == "" and w.isVisible()
    w.handle_key(Qt.Key_Escape, Qt.NoModifier)
    assert w.isVisible()  # overlay mode: stays on screen, keyboard goes back to the game
    w.overlay.setChecked(False)
    w.handle_key(Qt.Key_Escape, Qt.NoModifier)
    assert not w.isVisible()
    w.compact.setChecked(True)
    assert w.scroll.isHidden() and w.settings.data["compact"] is True


def test_banned_hero_blocked_from_typing_and_swaps(window):
    from PySide6.QtCore import Qt
    w = window
    w.toggle("cloak-dagger")  # ban step
    w.set_step("ally")
    w.search.setText("cnd")
    w.handle_key(Qt.Key_Return, Qt.NoModifier)
    assert w.picks["ally"] == [] and w.picks["ban"] == ["cloak-dagger"]
    w.toggle("mantis")
    w.select_slot("ally", 0)
    w.toggle("cloak-dagger")  # swap into a banned hero: refused
    assert w.picks["ally"] == ["mantis"] and "cloak-dagger" in w.picks["ban"]
    w.remove("ban", "cloak-dagger")  # unban from the Bans row
    w.toggle("cloak-dagger")
    assert "cloak-dagger" in w.picks["ally"]


def test_change_hotkey(window):
    from rivals_pick.hotkey import VK, GlobalHotkey
    w = window
    w.hotkey = GlobalHotkey(w.hotkey_name, w.toggle_visible)
    w.set_hotkey("Home")
    assert w.hotkey.vk == VK["Home"] and w.settings.data["hotkey"] == "Home"
    assert w.foot.text().startswith("Home show/hide")
    w.hotkey.unregister()


def test_recent_changes_and_new_badge(window):
    w = window
    w.set_step("enemy")
    for s in ["thor", "groot", "hela", "magik", "mantis", "luna-snow"]:
        w.toggle(s)
    w.select_slot("enemy", 2)
    w.toggle("iron-man")
    assert w.changes[-1][1] == "Enemy: Hela → Iron Man"
    assert len(w.changes) == 3 and not w.recent.isHidden()
    assert w.prev_top  # results computed


def test_played_and_result_saved(window):
    w = window
    w.set_step("enemy")
    for s in ["spider-man", "psylocke", "venom"]:
        w.toggle(s)
    w.set_played("storm")
    assert "Storm" in w.played_label.text()
    w.record_result(True)
    assert w.history.hero_record("storm") == (1, 0)
    assert w.picks["enemy"] == [] and w.played is None
    assert w.history.matches[-1]["style"].startswith("Dive")


def test_mini_overlay_shows_top3(window):
    w = window
    w.mini_action.setChecked(True)
    assert w.mini.isVisible() and w.settings.data["mini"] is True
    assert w.mini.row.count() >= 4  # title + 3 picks (image + text each)
    w.mini.moved.emit(10, 20)
    assert w.settings.data["mini_pos"] == [10, 20]
    w.mini_action.setChecked(False)
    assert not w.mini.isVisible()


def test_reset_stats(window):
    w = window
    w.set_played("storm")
    w.record_result(False)
    assert w.history.hero_record("storm") == (0, 1)
    assert w.reset_stats(confirm=False)
    assert w.history.matches == [] and not w.history.path.exists()
    assert w.history.path.with_suffix(".jsonl.bak").exists()


def test_pool_import_from_text_and_history(window):
    w = window
    for _ in range(3):
        w.set_played("psylocke")
        w.record_result(True)
    cands = w.pool_candidates("Hela 30 matches  Magik 20 matches")
    assert [s for s, _ in cands] == ["hela", "magik", "psylocke"]
    w.apply_pool([s for s, _ in cands], replace=True)
    assert w.settings.pool == ["hela", "magik", "psylocke"]


def test_pool_import_from_icons_with_records(window):
    from tests.test_profile import PASTED
    page = '<img alt="Magik"><img alt="Hela"><img alt="Storm">'
    cands = window.pool_candidates(PASTED, page)
    assert cands[:3] == [("magik", "3W 0L on profile"), ("hela", "2W 1L on profile"), ("storm", "0W 1L on profile")]


def test_profile_records_feed_scoring(window):
    from tests.test_profile import PASTED
    w = window
    w.pool_candidates(PASTED, '<img alt="Magik"><img alt="Hela"><img alt="Storm">')
    w.apply_pool(["magik", "hela"], replace=True)
    assert w.settings.data["profile_records"]["magik"] == [3, 0]
    p = w._personal()
    assert p["magik"][1:] == (3, 0) and p["magik"][0] > 0
    assert p["storm"][1:] == (0, 1)
    from rivals_pick import engine
    top = {s.slug: s for s in engine.suggest(w.heroes, w.meta, [], [], [], "duelist", 0.5, 60,
                                             personal=p)}
    assert "you: 3W 0L" in top["magik"].reasons
    w.set_played("magik")
    w.record_result(True)
    assert w._personal()["magik"][1:] == (4, 0)


def test_pool_import_real_layout(window):
    from tests.test_profile import REAL_HTML, REAL_TEXT
    cands = window.pool_candidates(REAL_TEXT, REAL_HTML)
    assert cands[:2] == [("spider-man", "3W 0L on profile"), ("star-lord", "2W 1L on profile")]


def test_settings_panel_pages(window):
    w = window
    p = w.settings_panel
    w.open_settings()
    assert not p.isHidden() and p.stack.currentIndex() == 0
    w.show_stats()
    assert "Logged here" in p.stats_label.text()
    p.key_box.setCurrentText("Home")
    assert w.hotkey_name == "Home"
    w.set_hotkey("End")
    assert p.key_box.currentText() == "End"
    # Display page checkboxes follow the actions both ways
    w.mini_action.setChecked(True)
    w.mini_action.setChecked(False)
    assert w.set_profile("https://rivalsdata.com/player/123456") .startswith("Linked")
    assert w.settings.data["uid"] == "123456"
    assert w.set_profile("") == "Profile unlinked."
    from tests.test_profile import REAL_HTML, REAL_TEXT
    w.import_pool()
    p.paste.setPlainText(REAL_TEXT)
    p.paste.html = REAL_HTML
    p.detect()
    assert len(p.checks) == 2
    p._apply(True)
    assert w.settings.pool == ["spider-man", "star-lord"]
    assert w.settings.data["profile_records"] == {"spider-man": [3, 0], "star-lord": [2, 1]}
    p.close_panel()
    assert p.isHidden()


def test_apply_tab_reading_notes_swaps(window):
    from rivals_pick.scoreboard import Reading
    w = window
    w.apply_reading(Reading("storm", ["hela", "thor", "mantis", "luna-snow", "magik"],
                            ["spider-man", "psylocke", "venom", "groot", "rocket-raccoon", "invisible-woman"], []))
    assert w.picks["enemy"][0] == "spider-man" and len(w.picks["ally"]) == 5 and w.played == "storm"
    w.apply_reading(Reading("storm", ["hela", "thor", "mantis", "luna-snow", "magik"],
                            ["iron-man", "psylocke", "venom", "groot", "rocket-raccoon", "invisible-woman"], []))
    assert w.changes[-1][1] == "Enemy: Spider-Man → Iron Man"
    w.apply_reading(Reading(None, [], [], []))
    assert "Couldn't read" in w.hint.text()


def test_teach_from_tab_then_read(window):
    from tests.test_scoreboard import ALLY, ENEMY, _scene
    w = window
    img = _scene(1728, 1080)
    w.on_scoreboard(img)
    assert w.last_reading.unknown == 12 and "not learned" in w.hint.text()
    w.open_settings("Tab scoreboard")
    p = w.settings_panel
    assert len(p.teach_combos) == 12
    for box, slug in zip(p.teach_combos, ALLY + ENEMY):
        box.setCurrentIndex(box.findData(slug))
    p._teach()
    assert "Learned 12" in p.tab_status.text()
    assert w.played == "hela" and w.picks["enemy"] == ENEMY
    assert (w.dir / "scoreboard_refs.json").exists()


def test_tab_setting_toggles_watcher(window):
    w = window
    w.open_settings("Tab scoreboard")
    w.settings_panel.tab_check.setChecked(True)
    assert w.settings.data["tab_read"] is True
    assert "Ready" in w.settings_panel.tab_status.text()
    w.settings_panel.tab_check.setChecked(False)
    assert w.settings.data["tab_read"] is False


def test_every_tab_read_updates_rows_and_keeps_unknown(window):
    from rivals_pick.scoreboard import HIDDEN, Reading, Slot
    w = window

    def reading(ally, enemy, me_row=1):
        slots = [Slot("ally", i, None, [], s) for i, s in enumerate(ally)]
        slots += [Slot("enemy", i, None, [], s) for i, s in enumerate(enemy)]
        return Reading(None, [], [], slots, me_row)

    # enemies not revealed yet: "?" stays empty
    w.apply_reading(reading(["thor", "hela", "magik", "mantis", "luna-snow", "groot"], [HIDDEN] * 6))
    assert w.played == "hela" and w.picks["ally"] == ["thor", "magik", "mantis", "luna-snow", "groot"]
    assert w.picks["enemy"] == []
    # revealed; one portrait unknown
    w.apply_reading(reading(["thor", "hela", "magik", "mantis", "luna-snow", "groot"],
                            ["venom", "psylocke", None, "storm", "loki", "rocket-raccoon"]))
    assert w.picks["enemy"] == ["venom", "psylocke", "storm", "loki", "rocket-raccoon"]
    # next Tab: the unknown one is recognised now, and an enemy swapped
    w.apply_reading(reading(["thor", "hela", "magik", "mantis", "luna-snow", "groot"],
                            ["venom", "iron-man", "spider-man", "storm", None, "rocket-raccoon"]))
    assert w.picks["enemy"] == ["venom", "iron-man", "spider-man", "storm", "loki", "rocket-raccoon"]
    assert any(t == "Enemy: Psylocke → Iron Man" for _, t in w.changes)
    # teammate swap
    w.apply_reading(reading(["thor", "hela", "magik", "mantis", "luna-snow", "bruce-banner"], [None] * 6))
    assert "bruce-banner" in w.picks["ally"] and "groot" not in w.picks["ally"]
    assert w.picks["enemy"][1] == "iron-man"
    w.new_match()
    assert w.tab_rows["enemy"] == [None] * 6


def test_your_hero_shown_in_your_team_row(window):
    w = window
    w.set_played("storm")
    assert "you: Storm" in w.team_rows["ally"].label.text()


def test_tab_status_line(window):
    w = window
    assert "off" in w.tab_status_text()
    w.set_tab_read(True)
    assert "on" in w.tab_status_text() and "waiting" in w.tab_status_text()
    from tests.test_scoreboard import _scene
    w.on_scoreboard(_scene(1728, 1080))
    assert "to teach" in w.tab_status_text()
    w.set_tab_read(False)


def test_blank_screen_read_changes_nothing(window):
    from rivals_pick.scoreboard import EMPTY, Reading, Slot
    w = window
    w.picks["enemy"] = ["venom"]
    w.tab_rows["enemy"][0] = "venom"
    slots = [Slot(side, i, None, [], EMPTY) for side in ("ally", "enemy") for i in range(6)]
    w.apply_reading(Reading(None, [], [], slots, None))
    assert w.picks["enemy"] == ["venom"] and "no scoreboard" in w.tab_watcher.status


def test_own_window_is_not_the_game():
    from rivals_pick import scoreboard
    assert scoreboard.is_own("Rivals DPS Pick 1.10.4", "RivalsDPSPick.exe")
    assert not scoreboard.is_game("Rivals DPS Pick 1.10.4", "RivalsDPSPick.exe")
    assert scoreboard.is_game("Marvel Rivals  ", "Marvel-Win64-Shipping.exe")


def _reading(ally, enemy, me_row=1):
    from rivals_pick.scoreboard import Reading, Slot
    slots = [Slot("ally", i, None, [], s) for i, s in enumerate(ally)]
    slots += [Slot("enemy", i, None, [], s) for i, s in enumerate(enemy)]
    return Reading(None, [], [], slots, me_row)


def test_overlay_counters_teamups_and_swap_alert(window):
    w = window
    w.mini_action.setChecked(True)
    w.apply_reading(_reading(["thor", "hela", "magik", "mantis", "luna-snow", "groot"],
                             ["venom", "psylocke", "storm", "loki", "rocket-raccoon", "hela"]))
    # every enemy gets a counter when one exists, never a banned hero
    assert "hela" in w.counters and w.counters["hela"][0] in w.by_slug
    # Team-Ups on your team: Hela + Thor (Ragnarok Rebirth), Mantis + Groot (Wild Wall)
    assert "Ragnarok Rebirth" in w.teamup_label.text() and "Wild Wall" in w.teamup_label.text()
    assert "⚡" in w.mini.info.text()
    assert w.mini.alert.isHidden()
    # an enemy swaps: the overlay blinks and says whether to switch
    w.apply_reading(_reading(["thor", "hela", "magik", "mantis", "luna-snow", "groot"],
                             ["venom", "iron-man", "storm", "loki", "rocket-raccoon", "hela"]))
    assert not w.mini.alert.isHidden()
    assert "Psylocke → Iron Man" in w.mini.alert.text()
    assert ("Switch to" in w.mini.alert.text()) or ("Stay on Hela" in w.mini.alert.text())
    assert w.mini._flash.isActive()


def test_switch_text_when_far_behind(window, monkeypatch):
    from rivals_pick import engine
    w = window
    w.played = "hela"
    S = engine.Suggestion
    monkeypatch.setattr(w, "_rank", lambda role, top: [S("storm", "Storm", 5, 0, 0), S("hela", "Hela", 2, 0, 0)])
    assert w.switch_text() == "Switch to Storm? (+3.0)"
    monkeypatch.setattr(w, "_rank", lambda role, top: [S("storm", "Storm", 5, 0, 0), S("hela", "Hela", 4.5, 0, 0)])
    assert w.switch_text() == "Stay on Hela"


def test_map_mode_nudges_picks(window):
    w = window
    w.set_map("convoy", "Midtown")
    assert w.map_label() == "Midtown (Convoy)" and "Midtown" in w.map_btn.text()
    res = w._rank("duelist", top=None)
    pun = next(s for s in res if s.slug == "the-punisher")
    assert any("Convoy" in r for r in pun.reasons)
    menu = w.map_menu()
    assert len(menu.actions()) == 1 + len(w.maps["modes"])
    w.set_map("nonsense")
    assert w.mode_key is None and w.map_label() == "Map: pick"


def test_match_history_auto_saves_and_detects_new_match(window):
    w = window
    w.set_map("domination", "Krakoa")
    w.apply_reading(_reading(["thor", "hela", "magik", "mantis", "luna-snow", "groot"],
                             ["venom", "psylocke", "storm", "loki", "rocket-raccoon", "hela"]))
    # next Tab shows two different teams: the last match is saved without a result
    w.apply_reading(_reading(["the-thing", "hela", "blade", "jubilee", "gambit", "magneto"],
                             ["angela", "hawkeye", "namor", "ultron", "white-fox", "rogue"]))
    last = w.history.matches[-1]
    assert last["won"] is None and last["auto"] and last["map"] == "Krakoa"
    assert last["enemies"] == ["venom", "psylocke", "storm", "loki", "rocket-raccoon", "hela"]
    assert w.picks["enemy"] == ["angela", "hawkeye", "namor", "ultron", "white-fox", "rogue"]
    assert w.mode_key is None  # map is per match
    # Won from the overlay menu saves this one with a result, and isn't saved twice
    n = len(w.history.matches)
    w.record_result(True)
    assert len(w.history.matches) == n + 1 and w.history.matches[-1]["won"] is True
    w.new_match()
    assert len(w.history.matches) == n + 1
    # result set later from My stats
    w.open_settings("My stats")
    w.settings_panel._set_result(n - 1, False)
    assert w.history.matches[n - 1]["won"] is False
    assert w.settings_panel.recent_box.count() == 2


def test_mini_menu_and_meta_change_alert(window):
    w = window
    w.mini_action.setChecked(True)
    from PySide6.QtCore import QPoint
    w._mini_menu(QPoint(0, 0))
    texts = [a.text() for a in w._menu.actions()]
    assert "Won ✓" in texts and "Lost ✗" in texts and "New match" in texts
    w._menu.close()
    old = {"fetched_at": "a", "heroes": {"hela": {"tier": "S", "winrate": 50, "games": 1}}}
    new = {"fetched_at": "b", "heroes": {"hela": {"tier": "B", "winrate": 50, "games": 1}}}
    w._meta_ready(old, "Meta from rivalsdata.com, cached 1 h ago")
    w._meta_ready(new, "Meta updated from rivalsdata.com (1 heroes)")
    assert "Hela S→B" in w.mini.alert.text() and "Hela S→B" in w.status.toolTip()
