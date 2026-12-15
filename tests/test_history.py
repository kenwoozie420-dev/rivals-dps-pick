from rivals_pick import history


def test_record_persist_and_summary(tmp_path):
    h = history.History(tmp_path / "h.jsonl")
    for won in (True, True, False):
        h.record("storm", won, ["thor"], ["hela"], [], "Dive comp")
    h.record("hela", False, [], [], [], "Brawl comp")
    h2 = history.History(tmp_path / "h.jsonl")
    assert h2.hero_record("storm") == (2, 1)
    s = h2.summary()
    assert s["wins"] == 2 and s["losses"] == 2
    assert s["heroes"][0] == ("storm", [2, 1])
    assert dict(s["styles"])["Brawl comp"] == [0, 1]


def test_personal_bonus_needs_three_games(tmp_path):
    h = history.History(tmp_path / "h.jsonl")
    h.record("storm", True, [], [], [], "x")
    h.record("storm", True, [], [], [], "x")
    assert h.personal_bonus("storm") == 0.0
    h.record("storm", True, [], [], [], "x")
    assert h.personal_bonus("storm") == 1.0
    for _ in range(3):
        h.record("hela", False, [], [], [], "x")
    assert h.personal_bonus("hela") == -1.0


def test_comp_style():
    assert history.comp_style("2-2-2  ·  Dive comp (3 dive heroes)") == "Dive comp"
    assert history.comp_style("Triple tank (3-1-2)  ·  Brawl comp (4 brawl heroes), 2 flyers") == "Triple tank + Brawl comp"


def test_unknown_results_and_set_result(tmp_path):
    h = history.History(tmp_path / "h.jsonl")
    h.record("storm", True, ["thor"], ["hela"], [], "x", mode="convoy", map_name="Midtown")
    h.record("storm", None, ["thor"], ["hela", "venom"], [], "x", mode="domination", auto=True)
    s = h.summary()
    assert (s["wins"], s["losses"], s["unknown"]) == (1, 0, 1)
    assert dict(s["maps"]) == {"Midtown": [1, 0]}
    assert h.hero_record("storm") == (1, 0)  # unknown results don't count
    (i, last), _ = h.recent(2)
    assert last["auto"] and last["won"] is None and i == 1
    h.set_result(i, False)
    h2 = history.History(tmp_path / "h.jsonl")
    assert h2.hero_record("storm") == (1, 1)
    assert dict(h2.summary()["maps"])["Domination"] == [0, 1]
    assert [i for i, _ in h2.recent(10)] == [1, 0]
