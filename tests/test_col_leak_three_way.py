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
