from guji_manager.ops import open_blank_cards as B


def _r(vol, u, a="1:1:1"):
    return {"vol": vol, "u": u, "a": a, "ai": "曰", "note": ""}


def test_plan_skips_open_answered_and_nonblank():
    rows = [_r("03", 1), _r("03", 2), _r("03", 3), _r("03", 4), _r("03", 4), _r("03", 5)]
    items = {"3": [{"u": 1, "state": "open"}, {"u": 5, "state": "closed"}]}
    cur = {1: "□", 2: "□", 3: "□", 4: "字", 5: "□"}
    pl = B.plan(rows, items, {("3", 2)}, lambda v, u: cur.get(u), cap=10)
    assert [r["u"] for r in pl["open"]] == [3, 5]               # 1 已有开着的卡；2 有人答；4 书文已有字（及重复）；5 旧卡已关照开
    assert pl["skip"] == {"已有开着的卡": 1, "已有用户／人裁作答": 1, "书文现字已不是 □": 1, "清单里重复": 1}


def test_plan_cap_and_unreadable():
    rows = [_r("03", u) for u in range(1, 6)]
    pl = B.plan(rows, {"3": []}, set(), lambda v, u: "□", cap=2)
    assert len(pl["open"]) == 2 and pl["over_cap"] == 3
    pl = B.plan(rows[:1], {"3": []}, set(), lambda v, u: None)
    assert pl["open"] == [] and "书文读不到这格（不开）" in pl["skip"]


def test_plan_same_address_open_card_other_u_goes_to_mismatch():
    rows = [_r("03", 7, "2:2:2")]
    items = {"3": [{"u": 99, "cell": "2:2:2", "state": "open"}, {"u": 7, "cell": "2:2:2", "state": "closed"}]}
    pl = B.plan(rows, items, set(), lambda v, u: "□")
    assert pl["open"] == [] and pl["u_mismatch"] == [("3", 7, "2:2:2")]
