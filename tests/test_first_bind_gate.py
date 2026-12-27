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


def test_check_off_switch(monkeypatch, tmp_path):
    fp = {5: _cut({"003:5:3:1": "甲", "003:5:3:2": "乙", "003:5:3:3": "丙"})}
    rs = [("003:5:2:1", "甲"), ("003:5:2:2", "乙"), ("003:5:2:3", "丙")]
    assert G.check("003", fp, rs)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_OK", "1")
    assert G.check("003", fp, rs)                                   # 没写理由不放行
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_WHY", "测试")
    assert G.check("003", fp, rs) == {}
    assert "测试" in (tmp_path / ".guji" / "first_bind_waive.log").read_text(encoding="utf-8")


def test_waiver_only_named_book_and_pages(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_WHY", "核过图，包字对、旧裁定错")
    fp = {4: _cut({"002:4:3:1": "甲", "002:4:3:2": "乙", "002:4:3:3": "丙"}),
          5: _cut({"002:5:3:1": "甲", "002:5:3:2": "乙", "002:5:3:3": "丙"})}
    rs = [(f"002:{p}:2:{i}", c) for p in (4, 5) for i, c in enumerate("甲乙丙", 1)]
    assert set(G.check("002", fp, rs)) == {4, 5}
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_OK", "002:4")
    assert set(G.check("002", fp, rs)) == {5}                       # 只放第 4 页
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_OK", "003:4,5")
    assert set(G.check("002", fp, rs)) == {4, 5}                    # 别的册的放行不管用


def test_002_p105_like_one_slot_shift_flagged_others_pass():
    chars = [chr(0x4e00 + i) for i in range(18)]                       # 18 格的现行字
    cut = {f"002:105:4:{i + 1}": c for i, c in enumerate(chars)}
    shifted = [(f"002:105:4:{i + 1}", chars[i + 1]) for i in range(15)] + [("002:105:4:16", "x"), ("002:105:4:17", "y")]
    out = G.suspect_pages({105: cut}, shifted)
    assert out[105][2] == "格+1" and out[105][0] >= 15
    assert G.suspect_pages({105: cut}, [(f"002:105:4:{i + 1}", "乙" if i % 2 else c) for i, c in enumerate(chars[:6])]) == {}


def test_soft_levels_pass_but_human_reader_unknown_still_block():
    chars = list("甲乙丙丁戊")
    cut = {f"002:4:2:{i + 1}": c for i, c in enumerate(chars)}
    class _C:  # 首次入账的页：格号→字
        def __init__(self, d): self.cells = [type("X", (), {"id": k, "c": v}) for k, v in d.items()]
    fp = {4: _C(cut)}
    shifted = [(f"002:4:2:{i}", chars[i]) for i in range(0, 4)]   # 每条在隔壁格(格+1)对上
    assert set(G.check("002", fp, shifted)) == {4}                                    # 级别不明：拦
    assert G.check("002", fp, [(k, v, "ai") for k, v in shifted[:2]] + [(k, v, "machine") for k, v in shifted[2:]]) == {}
    mix = [(k, v, "ai") for k, v in shifted[:3]] + [(shifted[3][0], shifted[3][1], "human")]
    assert set(G.check("002", fp, mix)) == {4}                                        # 有用户票：拦
    assert set(G.check("002", fp, [(k, v, "reader") for k, v in shifted])) == {4}


def test_void_hints_group_by_batch():
    rs = [("002:4:2:1", "甲", "ai", "B1"), ("002:4:2:2", "乙", "ai", "B1"), ("002:105:3:1", "丙", "machine", "B2"), ("002:9:1:1", "丁", "ai", "B3")]
    out = G.void_hints("002", rs, {4, 105})
    assert len(out) == 2 and "--batch B1" in out[0] and "--key 002:4:2:1" in out[0] and "B3" not in "".join(out)
