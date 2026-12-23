from types import SimpleNamespace as NS

from guji_manager.uid import first_bind_gate as G


def _cut(chars):
    return NS(cells=[NS(id=k, c=v) for k, v in chars.items()])


def _page(chars):
    return {f"003:5:2:{i}": c for i, c in enumerate(chars, 1)}


def test_flag_when_rulings_match_neighbour_column():
    cuts = {5: {**{f"003:5:3:{i}": c for i, c in enumerate("甲乙丙丁", 1)}, **{f"003:5:2:{i}": "无" for i in range(1, 5)}}}
    rs = [(f"003:5:2:{i}", c) for i, c in enumerate("甲乙丙丁", 1)]
    out = G.suspect_pages(cuts, rs)
    assert out == {5: (4, 4, "列+1", 0)}


def test_flag_one_slot_shift():
    cuts = {5: {f"003:5:2:{i}": c for i, c in enumerate("无甲乙丙丁", 1)}}
    rs = [(f"003:5:2:{i}", c) for i, c in enumerate("甲乙丙丁", 1)]
    assert list(G.suspect_pages(cuts, rs).values())[0][2] == "格+1"


def test_not_flagged_when_just_disagree_or_few_or_same():
    cuts = {5: {f"003:5:2:{i}": c for i, c in enumerate("甲乙丙丁", 1)}}
    assert G.suspect_pages(cuts, [(f"003:5:2:{i}", "戊") for i in range(1, 5)]) == {}          # 只是不同意，隔壁也对不上
    assert G.suspect_pages(cuts, [("003:5:2:1", "乙"), ("003:5:2:2", "丙")]) == {}              # 不足 3 条
    assert G.suspect_pages(cuts, [(f"003:5:2:{i}", c) for i, c in enumerate("甲乙丙丁", 1)]) == {}  # 原位全对


def test_check_off_switch(monkeypatch):
    fp = {5: _cut({"003:5:3:1": "甲", "003:5:3:2": "乙", "003:5:3:3": "丙"})}
    rs = [("003:5:2:1", "甲"), ("003:5:2:2", "乙"), ("003:5:2:3", "丙")]
    assert G.check("003", fp, rs)
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_OK", "1")
    assert G.check("003", fp, rs) == {}


def test_002_p105_like_one_slot_shift_flagged_others_pass():
    chars = [chr(0x4e00 + i) for i in range(18)]                       # 18 格的现行字
    cut = {f"002:105:4:{i + 1}": c for i, c in enumerate(chars)}
    shifted = [(f"002:105:4:{i + 1}", chars[i + 1]) for i in range(15)] + [("002:105:4:16", "x"), ("002:105:4:17", "y")]
    out = G.suspect_pages({105: cut}, shifted)
    assert out[105][2] == "格+1" and out[105][0] >= 15
    assert G.suspect_pages({105: cut}, [(f"002:105:4:{i + 1}", "乙" if i % 2 else c) for i, c in enumerate(chars[:6])]) == {}
