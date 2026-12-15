import json

from rivals_pick import portraits

SEARCH = {"query": {"pages": {
    "1": {"index": 2, "title": "File:Hero Card Black Widow.png",
          "imageinfo": [{"thumburl": "https://img/card.png", "url": "https://img/card-full.png"}]},
    "2": {"index": 1, "title": "File:Black Widow Default Costume LoC Icon.png",
          "imageinfo": [{"thumburl": "https://img/icon.png"}]},
}}}


def test_pick_image_prefers_best_ranked_title_match():
    assert portraits.pick_image(SEARCH, "Black Widow") == "https://img/icon.png"
    assert portraits.pick_image({"query": {"pages": {}}}, "Nobody") is None
    assert portraits.pick_image({}, "Nobody") is None


def test_download_caches_and_reuses(tmp_path):
    calls = []

    def fake_get(url):
        calls.append(url)
        if "api.php" in url:
            return json.dumps(SEARCH).encode()
        return b"\x89PNG" + b"0" * 500

    p = portraits.download_portrait(tmp_path, "black-widow", "Black Widow", get=fake_get)
    assert p and p.read_bytes().startswith(b"\x89PNG")
    n = len(calls)
    assert portraits.download_portrait(tmp_path, "black-widow", "Black Widow", get=fake_get) == p
    assert len(calls) == n  # second call served from cache


def test_user_png_wins(tmp_path):
    (tmp_path / "hela.png").write_bytes(b"x" * 10)
    (tmp_path / "hela.img").write_bytes(b"y" * 10)
    assert portraits.local_portrait(tmp_path, "hela").name == "hela.png"


def test_not_found_returns_none(tmp_path):
    get = lambda url: json.dumps({"query": {"pages": {}}}).encode()
    assert portraits.download_portrait(tmp_path, "x", "X", get=get) is None


def test_every_hero_has_a_bundled_portrait(tmp_path):
    from rivals_pick import data_store
    for h in data_store.load_heroes(tmp_path):
        p = portraits.local_portrait(tmp_path, h["slug"])
        assert p is not None and p.parent == portraits.BUNDLED, h["slug"]
        assert p.read_bytes()[:4] == b"\x89PNG"
