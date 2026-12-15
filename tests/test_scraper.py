import json
from datetime import datetime, timedelta, timezone

from rivals_pick import data_store, scraper

ROW = """<li><a href="/heroes/{slug}/stats"><span>{i}</span><img alt=""><span>{name}</span></a>
<div class="tier">{tier}</div><div>{wr}%</div><div>{pr}%</div><div>{br}%</div><div>{games}</div></li>"""


def fake_page(n=40):
    rows = [ROW.format(slug=f"hero-{i}", i=i, name=f"Hero {i}", tier="S+" if i == 0 else "B",
                       wr="51.5", pr="10.2", br="3.4", games="12,345") for i in range(n)]
    return "<html><body><h1>Heroes Stats</h1><ul>" + "\n".join(rows) + "</ul></body></html>"


def test_parse_rows():
    stats = scraper.parse_stats_page(fake_page())
    assert len(stats) == 40
    assert stats["hero-0"] == {"tier": "S+", "winrate": 51.5, "pickrate": 10.2, "banrate": 3.4, "games": 12345}
    assert stats["hero-5"]["tier"] == "B"


def test_fallback_to_snapshot_when_offline(tmp_path):
    snap = data_store.load_snapshot()

    def boom():
        raise OSError("offline")

    meta, msg = scraper.get_meta(tmp_path / "c.json", snap, fetch=boom)
    assert meta is snap and "snapshot" in msg


def test_uses_fresh_cache_without_fetching(tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text(json.dumps({"fetched_at": datetime.now(timezone.utc).isoformat(), "heroes": {"x": {}}}))

    def never():
        raise AssertionError("should not fetch")

    meta, _ = scraper.get_meta(cache, {}, fetch=never)
    assert meta["heroes"] == {"x": {}}


def test_stale_cache_refetches_and_writes(tmp_path):
    cache = tmp_path / "c.json"
    old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    cache.write_text(json.dumps({"fetched_at": old, "heroes": {}}))
    meta, msg = scraper.get_meta(cache, {}, fetch=lambda: {"a": {"winrate": 50}})
    assert meta["heroes"] == {"a": {"winrate": 50}}
    assert json.loads(cache.read_text())["heroes"] == {"a": {"winrate": 50}}


def test_tier_changes():
    from rivals_pick import scraper
    old = {"heroes": {"hela": {"tier": "S"}, "storm": {"tier": "B"}, "thor": {"tier": "A"}}}
    new = {"heroes": {"hela": {"tier": "A"}, "storm": {"tier": "S+"}, "thor": {"tier": "A"}, "blade": {"tier": "C"}}}
    assert scraper.tier_changes(old, new) == [("storm", "B", "S+"), ("hela", "S", "A")]
