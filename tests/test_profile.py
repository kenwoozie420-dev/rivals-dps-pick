from pathlib import Path

from rivals_pick import data_store, engine, profile

FIXTURE = Path(__file__).parent / "fixtures" / "profile_page.html"


def test_parse_profile_reads_visible_rank_not_scripts():
    p = profile.parse_profile(FIXTURE.read_text())
    assert p == {"name": "sharpcluster", "rank": "Platinum 1", "winrate": 80, "wins": 12, "losses": 3}


def test_parse_uid():
    assert profile.parse_uid("https://rivalsdata.com/player/1385614776") == "1385614776"
    assert profile.parse_uid(" 1385614776 ") == "1385614776"
    assert profile.parse_uid("sharpcluster") is None


def test_settings_pool_roundtrip(tmp_path):
    s = profile.Settings(tmp_path / "settings.json")
    s.toggle_pool("hela")
    s.data["uid"] = "1"
    s.save()
    s2 = profile.Settings(tmp_path / "settings.json")
    assert s2.pool == ["hela"] and s2.data["uid"] == "1"
    s2.toggle_pool("hela")
    assert profile.Settings(tmp_path / "settings.json").pool == []


def test_pool_boost_and_filter(tmp_path):
    heroes, meta = data_store.load_heroes(tmp_path), data_store.load_snapshot()
    base = {s.slug: s.score for s in engine.suggest(heroes, meta, [], [], top=50)}
    boosted = {s.slug: s for s in engine.suggest(heroes, meta, [], [], top=50, pool=["squirrel-girl"])}
    assert boosted["squirrel-girl"].score > base["squirrel-girl"]
    assert "in your hero pool" in boosted["squirrel-girl"].reasons
    only = engine.suggest(heroes, meta, [], [], top=50, pool=["squirrel-girl", "hela"], only_pool=True)
    assert {s.slug for s in only} == {"squirrel-girl", "hela"}


def _heroes():
    import json
    from rivals_pick.data_store import PACKAGE_DATA
    return json.loads((PACKAGE_DATA / "heroes.json").read_text(encoding="utf-8"))["heroes"]


def test_heroes_in_text_by_match_count():
    from rivals_pick.profile import heroes_in_text
    text = ("Top heroes\nStorm\n12 matches\n58% WR\nThe Thing\n40 matches\n"
            "Cloak &amp; Dagger\n7 matches\nThing\n")
    got = heroes_in_text(text, _heroes())
    assert [s for s, _ in got] == ["the-thing", "storm", "cloak-dagger"]
    assert got[0][1] == 40


def test_heroes_in_text_order_without_counts():
    from rivals_pick.profile import heroes_in_text
    got = heroes_in_text("Most played: Hela, Magik, Star-Lord. Hela again", _heroes())
    assert [s for s, _ in got] == ["hela", "magik", "star-lord"]
