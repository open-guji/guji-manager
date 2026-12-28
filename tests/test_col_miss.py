# -*- coding: utf-8 -*-
from __future__ import annotations

import numpy as np

from guji_manager import col_miss as CM

W, H = 1000, 1000


def _doc(n_body=7, ban_cells=0):
    lines, cols = [], []
    # 版心窗：离右缘 20–120；正文窗每列宽 100，依次往左
    lines.append({"col": 1, "x0": 20, "x1": 120})
    cols.append({"col": 1, "cells": [{"quad_page": [(30, 100), (110, 100), (110, 160), (30, 160)]}] * ban_cells})
    for i in range(n_body):
        x0 = 120 + i * 100
        lines.append({"col": i + 2, "x0": x0, "x1": x0 + 100})
        cols.append({"col": i + 2, "cells": [{"quad_page": [(x0 + 10, 100), (x0 + 90, 100), (x0 + 90, 900), (x0 + 10, 900)]}]})
    return {"lines": lines}, {"columns": cols}


def _gray(band=True):
    g = np.full((H, W), 255, np.uint8)
    for i in range(7):
        a = W - (120 + i * 100 + 90)
        g[100:900, a:a + 60] = 0 if False else 255
        g[100:900:6, a:a + 60] = 0                      # 字行：稀疏黑（行占比<0.5）
        g[100:900, a + 25:a + 35] = 0
    if band:
        g[100:900:6, 40:160] = 0
        g[100:900, 90:110] = 0
    return g


def test_class_b_hit_and_waiver_verdict():
    bd, rs = _doc()
    r = CM.check_page({"expected_cols": 8}, bd, rs, _gray())
    assert r and r["类"] == "B" and r["版心列"] == 1 and r["正文窗"] == 7 and r["应有"] == 8
    assert r["缺列x"][1] <= 200
    w = {"b": {"1:5:abc": {"verdict": "假"}}}
    assert CM.verdict_of(w, "b", "1", 5, "abc") == "假"
    assert CM.verdict_of(w, "b", "1", 5, "zzz") is None      # 包换了指纹就变，要重看


def test_quiet_cases():
    bd, rs = _doc()
    assert CM.check_page({"expected_cols": 8}, bd, rs, _gray(band=False)) is None   # 对侧没字
    assert CM.check_page({"expected_cols": 7}, bd, rs, _gray()) is None             # 列数对得上
    assert CM.check_page({}, bd, rs, _gray()) is None                               # 闸没记 expected_cols
    assert CM.check_page({"expected_cols": 9}, bd, rs, _gray()) is None            # 差得更多，别的检查管
    assert CM.check_page({"expected_cols": 8}, bd, rs, None) is None


def test_band_that_is_solid_black_edge_is_not_a_column():
    bd, rs = _doc()
    g = _gray(band=False)
    g[:, 40:160] = 0
    assert CM.check_page({"expected_cols": 8}, bd, rs, g) is None




def test_old_pack_without_row_segment_marks_col_miss_missing_not_zero(tmp_path):
    """旧包没有 row_segment（取包时该步缺了不报错）：整列漏切标 MISSING，不写 0，其余检查照常。"""
    import json
    from guji_manager import col_leak as CL
    d = tmp_path / "01"
    (d / "border_detect").mkdir(parents=True)
    (d / "border_detect" / "p0001.json").write_text(json.dumps({"borders": {"width": 100, "height": 100}}))
    res = CL.check_pack(d, lambda p: None)
    assert res["col_miss_checked"] == 0
    by = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("bk", "01", res, "2026-12-28T00:00:00Z")}
    assert by["COL_MISS_PAGES"]["value"] is None and by["COL_MISS_PAGES"]["quality"] == "MISSING"
