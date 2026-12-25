from guji_manager import col_leak as CL


def _res(**kw):
    base = {"checked_pages": 10, "ink_pages": 10, "uncovered_cols": [], "edge_strip_pages": [], "outer_strip_pages": [], "outer_strip_checked": 10}
    base.update(kw)
    return base


def test_not_computed_is_reported_not_zero():
    assert CL.three_way(None)["state"] == "none"
    assert CL.three_way(_res(checked_pages=0))["state"] == "none"
    assert "没算" in CL.three_way(_res(ink_pages=0))["text"]


def test_outer_not_computed_is_partial_and_warned():
    r = CL.three_way(_res(outer_strip_checked=0))
    assert r["state"] == "partial" and r["text"].startswith("⚠") and "没算" in r["text"]


def test_hit_in_any_of_three():
    r = CL.three_way(_res(edge_strip_pages=[{"页": 5, "缘": "左"}], outer_strip_pages=[{"页": 7, "侧": "对侧"}, {"页": 8, "侧": "同侧"}],
                         uncovered_cols=[{"页": 3, "列": 2, "原因": "x"}, {"页": 4, "列": 1, "原因": "banxin_by_cut"}]))
    assert r["state"] == "ok" and r["hit"] == [3, 5, 7]


def test_clean_ok():
    r = CL.three_way(_res())
    assert r["state"] == "ok" and not r["hit"]


def test_odd_col_count_and_disclaimer():
    tc = {i: 8 for i in range(1, 30)}
    tc[7] = 5
    r = CL.three_way(_res(text_col_counts=tc))
    assert r["odd_cols"] == [7] and "不代表没漏列" in r["text"]


def test_blocking_cols_exclude_margin_and_waived():
    res = {"uncovered_cols": [{"页": 3, "列": 1, "原因": "x"}, {"页": 4, "列": 1, "原因": "banxin_by_cut"},
                              {"页": 5, "列": 2, "原因": "banxin_merged"}, {"页": 6, "列": 2, "原因": "neighbor_leaf"}]}
    b, w = CL.blocking_cols("bk", res, {}, ws="w1")
    assert [x["页"] for x in b] == [3, 5] and not w          # banxin_merged 不自动排除
    b, w = CL.blocking_cols("bk", res, {"w1:bk:5": {"原因": "看图核过：题署叶", "依据": "p5.jpg"}}, ws="w1")
    assert [x["页"] for x in b] == [3]
    b2, _ = CL.blocking_cols("bk", res, {"w1:bk:5": {"原因": "r"}}, ws="w2")      # 别的书同名册不豁免
    assert [x["页"] for x in b2] == [3, 5]
    assert [x["页"] for x in b] == [3] and [x["页"] for x in w] == [5]


def test_default_mode_warn_and_env_override(monkeypatch):
    assert CL.load_thresholds()["uncovered"]["mode"] == "warn"      # 回放过了再转 block
    monkeypatch.setenv("GUJI_COL_LEAK_MODE", "block")
    assert CL.load_thresholds()["uncovered"]["mode"] == "block"


def test_round_check_block_logic(monkeypatch):
    from guji_manager import round_check as RC
    pl = {"col_leak": {"mode": "block", "uncovered_cols": [{"页": 3, "列": 1, "原因": "x"}]}}
    assert RC._col_leak_blocks(pl, "bk")           # 没设工作区认不出书 id＝不豁免
    monkeypatch.setattr(CL, "load_waivers", lambda *a, **k: {"w1:bk:3": {"原因": "r"}})
    monkeypatch.setattr(CL, "ws_id", lambda: "w1")
    assert not RC._col_leak_blocks(pl, "bk")
    pl["col_leak"]["uncovered_cols"] = [{"页": 3, "列": 1, "原因": "banxin_by_cut"}]
    assert not RC._col_leak_blocks(pl, "other")
