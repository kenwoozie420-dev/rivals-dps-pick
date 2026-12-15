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


PASTED = """Heroes
KDAWR
* 11.7419.3 / 5.0 / 4.0
100% WR3W - 0L
* 6.5119.7 / 4.3 / 1.3
67% WR2W - 1L
* 1.251.0 / 4.0 / 4.0
0% WR0W - 1L
Played with
* pennysud 15 Games
80% WR12W - 3L
"""


def test_heroes_section_records():
    from rivals_pick.profile import heroes_section_records
    assert heroes_section_records(PASTED) == [(3, 0), (2, 1), (0, 1)]


def test_heroes_in_html_from_icons():
    from rivals_pick.profile import heroes_in_html
    page = ('<a href="/heroes/storm/stats"><img src="https://cdn.x/heroes/storm.png"></a>'
            '<img alt="Star-Lord"><img src="/img/hero_the_thing_icon.webp"><img src="/x/logo.png">'
            '<img title="Cloak &amp; Dagger">')
    assert heroes_in_html(page, _heroes()) == ["storm", "star-lord", "the-thing", "cloak-dagger"]


REAL_TEXT = """Rivals Data
Leaderboard
Heroes
Team-Ups
Crosshairs
sharpcluster
Platinum 1
75 RS
80% WR12W - 3L
Socials
Heroes
KDAWR
* 11.7419.3 / 5.0 / 4.0
100% WR3W - 0L
* 6.5119.7 / 4.3 / 1.3
67% WR2W - 1L
Played with
* pennysud 15 Games
80% WR12W - 3L
Crosshairs
Competitive
15h ago
"""

REAL_HTML = ('<nav><a href="/stats">Heroes</a><a href="/crosshairs">Crosshairs</a></nav>'
             '<img alt="" src="https://cdn.rivalsdata.com/assets/icons/31016213.webp">'
             '<p>80<!-- -->% WR</p><p>12<!-- -->W<!-- --> - 3L</p>'
             '<p>Heroes</p><img alt="" src="/assets/heroes/spider-man.webp"><span>100% WR</span>'
             '<img alt="" src="/assets/heroes/star-lord.webp"><span>67% WR</span>'
             '<p>Played with</p><img src="/assets/heroes/hela.webp">Competitive'
             '<img src="/assets/heroes/blade.webp">')


def test_hulk_icon_alias():
    from rivals_pick.profile import heroes_in_html
    assert heroes_in_html('<img src="/assets/heroes/bruce-banner.webp">', _heroes()) == ["bruce-banner"]


def test_real_layout_skips_menu_overview_and_matches():
    from rivals_pick.profile import heroes_in_html, heroes_section, heroes_section_records
    assert heroes_section_records(REAL_TEXT) == [(3, 0), (2, 1)]
    assert heroes_in_html(heroes_section(REAL_HTML), _heroes()) == ["spider-man", "star-lord"]
