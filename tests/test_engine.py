from rivals_pick import data_store, engine



def heroes_and_meta(tmp_path):
    return data_store.load_heroes(tmp_path), data_store.load_snapshot()


def test_all_heroes_have_meta_and_valid_roles(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    assert {h["role"] for h in heroes} == {"vanguard", "duelist", "strategist"}
    missing = [h["slug"] for h in heroes if h["slug"] not in meta["heroes"]]
    assert missing == []
    slugs = {h["slug"] for h in heroes}
    for h in heroes:
        for s in h.get("strong_vs", []) + h.get("weak_vs", []):
            assert s in slugs, (h["slug"], s)


def test_bans_and_allies_are_excluded(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    res = engine.suggest(heroes, meta, enemy=[], bans=["star-lord"], allies=["spider-man"], top=50)
    names = {s.slug for s in res}
    assert "star-lord" not in names and "spider-man" not in names
    assert all(h["role"] == "duelist" for h in heroes if h["slug"] in names)


def test_flyers_push_hitscan_up(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    enemy = ["storm", "iron-man", "human-torch", "ultron", "angela", "phoenix"]
    res = engine.suggest(heroes, meta, enemy=enemy, bans=[], top=3)
    assert any(s.slug in {"the-punisher", "hela", "black-widow", "star-lord"} for s in res)


def test_enemy_pick_does_not_block_mirror(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    res = engine.suggest(heroes, meta, enemy=["hela"], bans=[], top=50)
    assert "hela" in {s.slug for s in res}


def test_describe_comp(tmp_path):
    heroes, _ = heroes_and_meta(tmp_path)
    by = {h["slug"]: h for h in heroes}
    label = engine.describe_comp([by[s] for s in ["spider-man", "psylocke", "magik", "venom"]])
    assert label.startswith("Dive comp")


def test_small_sample_is_shrunk():
    big = engine.adjusted_winrate({"winrate": 60, "games": 20000})
    small = engine.adjusted_winrate({"winrate": 60, "games": 200})
    assert big > small > 50
