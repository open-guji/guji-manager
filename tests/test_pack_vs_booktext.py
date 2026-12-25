"""pack_vs_booktext：A+B／C／D 口径与干净页、短页不误报（用例来自 CV4 12-23 测试用例.md 的形状）。"""
from guji_manager.ops import pack_vs_booktext as P


def _col(col, ids_chars, ok=True, error=None):
    return {"col": col, "ok": ok, "error": error, "chars": [{"id": i, "char": c, "admit": True} for i, c in ids_chars]}


def _page(ncols=8, rows=21, ch="字"):
    return [_col(c, [(f"30:9:{c}:{r}", ch) for r in range(1, rows + 1)]) for c in range(1, ncols + 1)]


def _world(cols, drop_col=None, shift_chars=0):
    id2u, u2c = {}, {}
    u = 1000
    for c in cols:
        for x in c["chars"]:
            u += 1
            id2u[x["id"]] = u
            if c["col"] != drop_col:
                u2c[u] = x["char"]
    return id2u, u2c


def test_clean_page_not_flagged():
    cols = _page()
    id2u, u2c = _world(cols)
    assert P.page_report(cols, id2u, u2c, 8)["flags"] == []


def test_missing_column_flags_A_and_B():
    cols = _page()
    id2u, u2c = _world(cols, drop_col=1)                      # 书文缺最右列
    r = P.page_report(cols, id2u, u2c, 7)
    assert r["flags"] == ["A+B"] and r["A_miss"] == 21


def test_short_page_with_same_cols_not_flagged_by_A_alone():
    cols = _page(ncols=3, rows=4)                             # 卷末短页：缺 u 不到 10
    id2u, u2c = _world(cols, drop_col=1)
    assert P.page_report(cols, id2u, u2c, 2)["flags"] == []


def test_A_without_B_not_flagged():
    cols = _page()
    id2u, u2c = _world(cols, drop_col=1)
    assert P.page_report(cols, id2u, u2c, 8)["flags"] == []   # 列数够，只缺 u：单看 A 不报


def test_C_only_same_cols_every_column_shifted():             # 30:123：列数相同、每列错一字
    cols = _page()
    id2u, u2c = _world(cols)
    for u in list(u2c)[:40]:
        u2c[u] = "错"
    r = P.page_report(cols, id2u, u2c, 8)
    assert r["flags"] == ["C"]


def test_C_small_diff_not_flagged():
    cols = _page()
    id2u, u2c = _world(cols)
    for u in list(u2c)[:9]:                                   # 人裁改字，干净页最高 9 格
        u2c[u] = "改"
    assert P.page_report(cols, id2u, u2c, 8)["flags"] == []


def test_D_non_body_columns():                                # 汉书 12：相邻两列 0 格、拒因 non_body_column
    cols = _page(ncols=6)
    cols += [_col(7, [], ok=False, error="未过交接闸: non_body_column：…"), _col(8, [], ok=False, error="未过交接闸: non_body_column：…")]
    id2u, u2c = _world(cols)
    r = P.page_report(cols, id2u, u2c, 6)
    assert r["flags"] == ["D"] and r["D_cols"] == [7, 8]


def test_D_banxin_not_flagged():
    cols = _page(ncols=7)
    cols.append(_col(8, [], ok=False, error="未过交接闸: non_body_column：Step1 判定本列位是banxin，非正文"))
    id2u, u2c = _world(cols)
    assert P.page_report(cols, id2u, u2c, 7)["flags"] == []
    cols[-1]["error"] = "未过交接闸: non_body_column：切字兜底判定本列位是版心（书口），非正文——贴边"
    assert P.page_report(cols, id2u, u2c, 7)["flags"] == []


def test_E_single_missing_cell_listed_but_not_flagged():
    cols = _page(ncols=2, rows=3)
    id2u, u2c = _world(cols)
    gone = id2u["30:9:1:1"]
    del u2c[gone]                                             # 书文缺一格（列首）
    r = P.page_report(cols, id2u, u2c, 2)
    assert r["flags"] == [] and [e["id"] for e in r["E_cells"]] == ["30:9:1:1"] and r["E_cells"][0]["why"] == "书文无此u"
    assert P.page_report(cols, id2u, u2c, 2, retired={gone})["E_cells"] == []   # 退役号不列
    r2 = P.page_report(cols, {k: v for k, v in id2u.items() if k != "30:9:1:1"}, u2c, 2)
    assert r2["E_cells"][0]["why"] == "账无号"


def test_E2_unadmitted_char_without_cell_listed():
    cols = _page(ncols=1, rows=3)
    cols[0]["chars"][1]["admit"] = False                      # 待审格：包里读出字、没放行
    id2u, u2c = _world(cols)
    gone = id2u["30:9:1:2"]
    del u2c[gone]
    r = P.page_report(cols, id2u, u2c, 1)
    assert [e["id"] for e in r["E2_cells"]] == ["30:9:1:2"] and r["E_cells"] == []
    u2c[gone] = "□"                                           # 书文留了 □ 格就不列
    assert P.page_report(cols, id2u, u2c, 1)["E2_cells"] == []


def test_E3_pack_cell_without_char_and_no_booktext_cell():
    cols = _page(ncols=1, rows=3)
    cols[0]["chars"][2]["char"] = None                         # 包里这格没读出字
    id2u, u2c = _world(cols)
    del u2c[id2u["30:9:1:3"]]
    r = P.page_report(cols, id2u, u2c, 1)
    assert [e["id"] for e in r["E3_cells"]] == ["30:9:1:3"]
    u2c[id2u["30:9:1:3"]] = "□"
    assert P.page_report(cols, id2u, u2c, 1)["E3_cells"] == []


def test_stacked_cells_align_with_subcells_both_ways():
    cols = [_col(1, [("03:35:3:14", "士"), ("03:35:3:15", "子")])]
    id2u = {"03:35:3:14.1": 8483, "03:35:3:14.2": 24302, "03:35:3:15": 5}
    u2c = {8483: "十", 24302: "一", 5: "子"}
    assert P.page_report(cols, id2u, u2c, 1)["E2_cells"] == [] and P.page_report(cols, id2u, u2c, 1)["E_cells"] == []
    del u2c[24302]                                             # 子格 N.2 没落书文 → 照常报
    assert [e["u"] for e in P.page_report(cols, id2u, u2c, 1)["E_cells"]] == [24302]
    cols2 = [_col(1, [("03:35:3:14.1", "十"), ("03:35:3:14.2", "一")])]       # 包拆、账是整格
    assert P.page_report(cols2, {"03:35:3:14": 9}, {9: "十"}, 1)["E_cells"] == []


def test_e3_skips_blank_ink_excluded_keeps_seal_cells():
    cols = [{"col": 1, "chars": [
        {"id": "1:1:1", "char": None, "admit": False, "doubts": ["lane_seal"]},
        {"id": "1:1:2", "char": None, "admit": False, "doubts": ["blank_ink"]},
        {"id": "1:1:3", "char": None, "admit": False, "doubts": ["excluded"]},
        {"id": "1:1:4", "char": None, "admit": False, "doubts": ["occluded"]}]}]
    r = P.page_report(cols, {"1:1:1": 1, "1:1:2": 2, "1:1:3": 3, "1:1:4": 4}, {}, 0)
    assert [c["id"] for c in r["E3_cells"]] == ["1:1:1", "1:1:4"]
    assert r["E3_cells"][0]["why"].startswith("印章")
