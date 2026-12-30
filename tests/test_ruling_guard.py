"""改书文的闸 ops/ruling_guard：只挡“这批把人裁过的格改成别的字”。"""
from guji_manager.ops import ruling_guard as G


def _doc(chars: dict, retired=()):
    cells = [{"u": u, "c": c, "a": f"1:1:{u}"} for u, c in chars.items()]
    return {"pages": [{"page": 1, "columns": [{"cells": cells}]}], "u_retired": list(retired)}


def _row(u, value, ts="2026-12-01T00:00:00Z", **kw):
    return {"id": f"e{u}{ts}", "book": "001", "u": u, "kind": "confirm", "value": value, "level": "human", "ts": ts, "confirmed": 1, "k": f"1:1:{u}", **kw}


def test_only_changed_cells_that_differ_from_latest_ruling():
    base = _doc({1: "祗", 2: "卑", 3: "甲", 4: "舊", 5: "□"})
    head = _doc({1: "祇", 2: "卑", 3: "乙", 4: "新", 5: "丙"})
    rows = [_row(1, "祗"), _row(2, "俾"),                                   # 2 格本来就不同但这批没动：不归本闸
            _row(3, "甲"), _row(3, "乙", ts="2026-12-02T00:00:00Z"),        # 看最新一条
            _row(4, "新"), _row(5, "□")]                                    # 改成裁定字放行；裁“无字”被填字要挡
    bad, gone = G.check_vol(rows, "001", base, head, {})
    assert sorted((x["u"], x["want"], x["got"]) for x in bad) == [(1, "祗", "祇"), (5, "□", "丙")] and gone == []


def test_codepoint_normalisation_and_new_volume():
    head = _doc({1: "爲"})
    assert G.check_vol([_row(1, "為")], "001", _doc({1: "甲"}), head, {"爲": "為"}) == ([], [])
    assert G.check_vol([_row(1, "為")], "001", None, head, {})[0]          # 整册新进 main 也查


def test_retired_and_deleted():
    base = _doc({1: "甲", 2: "乙"})
    merged = _doc({1: "丙"}, retired=[{"u": 2, "into": 1}])
    assert G.changed_cells(base, merged)[2] == {1, 2}
    assert [x["u"] for x in G.check_vol([_row(2, "乙", k="")], "001", base, merged, {})[0]] == [1]   # 裁定记在旧号上
    bad, gone = G.check_vol([_row(2, "乙", k="")], "001", base, _doc({1: "甲"}), {})
    assert bad == [] and [x["u"] for x in gone] == [2]


def test_override_needs_later_user_words():
    rows = G.overrides("ws\t001\t1\t祇\tcmsg_abc\t2026-12-05T00:00:00Z\nws\t001\t2\t祇\t用户说的\t2026-12-05T00:00:00Z\n")
    assert len(rows) == 1                                                    # 没有消息号／票号的行不认
    assert G.overridden(rows, "ws", "01", 1, "祇", "2026-12-01T00:00:00Z") == "cmsg_abc"
    assert G.overridden(rows, "ws", "001", 1, "祇", "2026-12-09T00:00:00Z") == ""      # 出处比裁定早
    assert G.overridden(rows, "ws", "001", 1, "祗", "2026-12-01T00:00:00Z") == ""      # 字不对


def test_registered_cells_are_listed_not_blocked():
    x = {"vol": "001", "u": 7, "ruled_u": 3, "got": "乙"}
    assert G.registered(x, {("001", 3)}, {}) == "裁定未落已核.tsv"                      # 裁定记的旧号在已核里
    assert G.registered(x, set(), {("001", "7"): "停收"}) == ""                        # 暂缓只认改后是 □
    assert G.registered({**x, "got": "□"}, set(), {("001", "7"): "停收"}) == "暂缓：停收"
    assert G.registered(x, {("002", 7)}, {}) == ""


def test_unverifiable_author_is_not_blocking():
    row = {"id": "e1", "level": "human", "u": 1, "book": "001", "value": "卑", "extra": "{}"}
    assert G.unverified("ws", {**row, "submitted_by": "claude-newchar-review"})
    assert G.unverified("ws", {**row, "submitted_by": "sheldon"}) == ""                 # 本人显示名没凭据照挡


def test_later_skip_does_not_shadow_ruling():
    rows = [_row(1, "為"), _row(1, "", ts="2026-12-02T00:00:00Z", kind="skip")]
    bad, _ = G.check_vol(rows, "001", _doc({1: "為"}), _doc({1: "甲"}), {})
    assert [x["u"] for x in bad] == [1]


def test_char_rows_are_protected():
    rows = [_row(1, "為", kind="char")]
    assert [x["u"] for x in G.check_vol(rows, "001", _doc({1: "為"}), _doc({1: "甲"}), {})[0]] == [1]
    rows = [_row(1, "舊"), _row(1, "新", ts="2026-12-02T00:00:00Z", kind="char")]          # 后点的字为准
    assert G.check_vol(rows, "001", _doc({1: "舊"}), _doc({1: "新"}), {}) == ([], [])


def test_later_seg_defect_does_not_shadow_but_not_a_char_does():
    base, head = _doc({1: "為"}), _doc({1: "甲"})
    rows = [_row(1, "為"), _row(1, "", ts="2026-12-02T00:00:00Z", kind="seg_defect")]
    assert [x["u"] for x in G.check_vol(rows, "001", base, head, {})[0]] == [1]
    rows = [_row(1, "為"), _row(1, "", ts="2026-12-02T00:00:00Z", kind="not_a_char")]
    assert G.check_vol(rows, "001", base, head, {})[0] == []
