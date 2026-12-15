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
    assert "Dive comp" in label and label.startswith("2-2-0") is False


def test_small_sample_is_shrunk():
    big = engine.adjusted_winrate({"winrate": 60, "games": 20000})
    small = engine.adjusted_winrate({"winrate": 60, "games": 200})
    assert big > small > 50


def test_role_shape_and_triple_labels(tmp_path):
    heroes, _ = heroes_and_meta(tmp_path)
    by = {h["slug"]: h for h in heroes}
    team = [by[s] for s in ["thor", "groot", "emma-frost", "hela", "mantis", "luna-snow"]]
    assert engine.role_shape(team) == "Triple tank (3-1-2)"
    assert engine.role_shape([by[s] for s in ["thor", "hela", "mantis"]]) == "1-1-1"


def test_triple_tank_boosts_anti_tank(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    enemy = ["thor", "groot", "emma-frost", "hela", "mantis", "luna-snow"]
    res = {s.slug: s for s in engine.suggest(heroes, meta, enemy, [], top=50)}
    assert "anti-tank vs triple tank" in res["wolverine"].reasons
    assert "anti-tank vs triple tank" not in res["hela"].reasons


def test_missing_role(tmp_path):
    heroes, _ = heroes_and_meta(tmp_path)
    by = {h["slug"]: h for h in heroes}
    assert engine.missing_role([]) is None
    assert engine.missing_role([by[s] for s in ["hela", "magik", "storm", "mantis", "luna-snow"]]) == "vanguard"
    assert engine.missing_role([by[s] for s in ["thor", "groot", "hela", "mantis", "luna-snow"]]) == "duelist"
    one_three_one = [by[s] for s in ["groot", "dpspool", "hela", "hawkeye", "jubilee"]]
    assert engine.missing_roles(one_three_one) == ["vanguard", "strategist"]


def test_ban_suggestions_skip_taken(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    top = engine.ban_suggestions(meta, heroes, exclude=["devil-dinosaur"], top=3)
    assert top[0] == "gambit" and "devil-dinosaur" not in top and len(top) == 3


def test_match_heroes(tmp_path):
    heroes, _ = heroes_and_meta(tmp_path)
    first = lambda q: engine.match_heroes(heroes, q)[0]["slug"]
    assert first("sp") == "spider-man"
    assert first("sl") == "star-lord"
    assert first("ws") == "winter-soldier"
    assert first("punisher") == "the-punisher"
    assert first("cnd") == "cloak-dagger"
    assert first("hulk") == "bruce-banner"
    assert first("mag") in {"magik", "magneto"}
    assert engine.match_heroes(heroes, "zzz") == []


def test_personal_record_bonus(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    base = {s.slug: s.score for s in engine.suggest(heroes, meta, [], [], top=60)}
    res = {s.slug: s for s in engine.suggest(heroes, meta, [], [], top=60, personal={"storm": (1.0, 3, 0)})}
    assert res["storm"].score == base["storm"] + 1.0 and "you: 3W 0L" in res["storm"].reasons


def test_teamups_load_and_match(tmp_path):
    heroes, _ = heroes_and_meta(tmp_path)
    ups = data_store.load_teamups(heroes)
    assert len(ups) >= 100  # every bundled pair resolves to known heroes
    assert ("Abyssal Flames", "venom") in engine.teamups_with("phoenix", ["venom", "luna-snow"], ups)
    assert ("Abyssal Flames", "phoenix") in engine.teamups_with("venom", ["phoenix"], ups)
    # any Deadpool role counts for "deadpool"
    assert any(n == "Hel-Yeah, Honey" for n, _ in engine.teamups_with("hela", ["tankpool"], ups))
    active = engine.active_teamups(["hela", "thor", "mantis"], ups)
    assert ("Ragnarok Rebirth", ["hela", "thor"]) in active


def test_teamup_bonus_lifts_partner(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    ups = data_store.load_teamups(heroes)
    plain = {s.slug: s.score for s in engine.suggest(heroes, meta, [], [], ["venom"], top=None)}
    boosted = engine.suggest(heroes, meta, [], [], ["venom"], top=None, teamups=ups)
    ph = next(s for s in boosted if s.slug == "phoenix")
    assert ph.score > plain["phoenix"]
    assert any("Abyssal Flames" in r for r in ph.reasons)


def test_mode_bonus(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    modes = data_store.load_maps()["modes"]
    by = {h["slug"]: h for h in heroes}
    assert engine.mode_bonus(by["the-punisher"], modes["convoy"])[0] > 0
    assert engine.mode_bonus(by["the-punisher"], modes["domination"])[0] < 0
    assert engine.mode_bonus(by["the-punisher"], None) == (0.0, [])
    maps = data_store.load_maps()["maps"]
    assert {m["mode"] for m in maps} == set(modes)


def test_counter_for_one_enemy(tmp_path):
    heroes, meta = heroes_and_meta(tmp_path)
    slug, reasons = engine.counter_for(heroes, meta, "hela")
    hero = next(h for h in heroes if h["slug"] == slug)
    assert "hela" in hero.get("strong_vs", []) or set(hero.get("strong_vs_tags", [])) & {"poke", "hitscan", "burst"}
    # a hero from your pool wins when it counters at all
    pool_pick, _ = engine.counter_for(heroes, meta, "hela", pool=["psylocke"])
    assert pool_pick == "psylocke"
    # banned heroes are never suggested
    assert engine.counter_for(heroes, meta, "hela", blocked={slug})[0] != slug
    assert engine.counter_for(heroes, meta, "nobody") is None


def test_switch_advice(tmp_path):
    S = engine.Suggestion
    ranked = [S("a", "A", 3.0, 0, 0), S("b", "B", 1.5, 0, 0), S("c", "C", 2.5, 0, 0)]
    assert engine.switch_advice(ranked, "b") == ("a", 1.5)
    assert engine.switch_advice(ranked, "c") is None  # within the margin
    assert engine.switch_advice(ranked, "a") is None
    assert engine.switch_advice(ranked, None) is None
    assert engine.switch_advice(ranked, "zzz") is None
