"""整页／半页漏切自检（汉书 14:141，12-22）。"""
from __future__ import annotations

import json

import numpy as np

from guji_manager import page_leak as PL
from guji_manager import round_check as RC


def _blank(h=400, w=300):
    a = np.full((h, w), 255, np.uint8)
    for x in range(30, w - 20, 60):        # 界行线（细竖线）
        a[20:h - 20, x:x + 1] = 0
    return a


def _text(h=400, w=300, frac=0.15, seed=0):
    a = _blank(h, w)
    rng = np.random.default_rng(seed)
    body = a[int(h * .1):int(h * .9), int(w * .1):int(w * .9)]
    body[rng.random(body.shape) < frac] = 0
    return a


def _table(h=400, w=300):
    a = _text(h, w, 0.05)
    for y in (100, 160, 220, 280):          # 内部贯穿横线
        a[y:y + 3, 10:w - 10] = 0
    return a


def test_whole_page_leak_blocks_only_real_text_pages():
    imgs = {1: _text(seed=1), 2: _text(seed=2), 3: _text(seed=3), 4: _text(seed=4),   # 正常页有格
            5: _text(seed=5),            # 满页正文而 0 格 → 挡
            6: _blank(),                 # 空白页 0 格 → 不报
            7: _table(),                 # 表页 0 格 → 不报
            8: _text(seed=8)}            # 在非正文名单里 → 不报
    counts = {1: 160, 2: 170, 3: 150, 4: 165, 5: 0, 6: 0, 7: 0, 8: 0}
    got = PL.find_page_leaks(counts, imgs.get, {"8": "cover"})
    assert [x["页"] for x in got["block"]] == [5]
    assert got["warn"] == []
    assert got["median_cells"] == 162.5


def test_half_page_leak_warns_but_does_not_block():
    imgs = {p: _text(seed=p) for p in range(1, 7)}
    counts = {1: 160, 2: 170, 3: 150, 4: 165, 5: 20, 6: 160}      # p5 只切出 20 格而墨量与别页一样
    got = PL.find_page_leaks(counts, imgs.get)
    assert got["block"] == []
    assert [x["页"] for x in got["warn"]] == [5]
    # 同样少格但墨量低（章末短页）不报
    imgs[5] = _text(seed=5, frac=0.04)
    got = PL.find_page_leaks(counts, imgs.get)
    assert got["warn"] == []


def test_missing_raw_image_is_not_judged():
    got = PL.find_page_leaks({1: 0, 2: 100}, lambda p: None)
    assert got == {"block": [], "warn": [], "median_cells": 0, "checked": 0}


def test_page_cell_counts_reads_decide_layer_including_zero_pages(tmp_path):
    d = tmp_path / "046" / "char_decide"
    d.mkdir(parents=True)
    ch = [{"id": "046:1:1:1", "char": "書", "admit": True}, {"id": "046:1:1:2", "channel": "excluded"}]
    (d / "p0001.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": ch}]}}), encoding="utf-8")
    (d / "p0002.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": []}]}}), encoding="utf-8")
    assert PL.page_cell_counts(tmp_path / "046") == {1: 1, 2: 0}


def test_verdict_line_reports_page_leak_and_blocks_pass():
    s = {"book": "14", "pack_got": "P", "main": "M", "pass": False,
         "gate": {"blocked": False, "n_regress": 0, "n_bad_pages": 0, "n_known": 0},
         "premain": {"hits": 0, "cols": 0, "pass": True}, "pending": {"total": 0, "cells": 10, "by_layer": {}},
         "page_leak": {"block": [{"页": 141, "格": 0, "墨": 0.14}], "warn": [{"页": 9, "格": 5, "中位格": 160, "墨": 0.1, "中位墨": 0.12}]}}
    line = RC.verdict_line(s)
    assert "整页漏切：p141" in line and "半页漏切候选：p9" in line


def test_page_types_from_border_gate_exclude_table_pages_even_without_long_hlines(tmp_path):
    d = tmp_path / "11" / "border_detect_gate"
    d.mkdir(parents=True)
    for pg, ty in ((1, "body"), (2, "body"), (3, "table")):
        (d / f"p{pg:04d}.json").write_text(json.dumps({"border_detect_gate_manifest": {"page_type": ty}}), encoding="utf-8")
    pt = PL.page_types(tmp_path / "11")
    assert pt == {1: "body", 2: "body", 3: "table"}
    imgs = {1: _text(seed=1), 2: _text(seed=2), 3: _text(seed=3)}          # p3 是栏线表：没有长横线，靠页型排除
    got = PL.find_page_leaks({1: 0, 2: 150, 3: 0}, imgs.get, ptypes=pt)
    assert [x["页"] for x in got["block"]] == [1]


def test_table_page_misjudged_body_by_gate_is_excluded_by_hlines():
    imgs = {1: _text(seed=1), 2: _text(seed=2), 3: _text(seed=3), 4: _table()}
    got = PL.find_page_leaks({1: 150, 2: 160, 3: 155, 4: 0}, imgs.get, ptypes={1: "body", 2: "body", 3: "body", 4: "body"})
    assert got["block"] == []


def test_rejected_columns_reports_zero_cell_columns_with_gate_error_on_busy_pages(tmp_path):
    d = tmp_path / "13" / "char_decide"
    d.mkdir(parents=True)
    busy = [{"chars": [{"id": f"13:24:{c}:{i}", "char": "字", "admit": True} for i in range(1, 22)], "col": c} for c in (1, 2, 5, 6)]
    bad = [{"chars": [], "col": c, "error": "未过交接闸: non_body_column：假竖线劈开的半列"} for c in (3, 4)]
    (d / "p0024.json").write_text(json.dumps({"char_decide": {"columns": busy + bad}}), encoding="utf-8")
    (d / "p0025.json").write_text(json.dumps({"char_decide": {"columns": bad}}), encoding="utf-8")    # 整页都是拒列：归整页那一路，不在这里报
    got = PL.rejected_columns(tmp_path / "13")
    assert [(x["页"], x["列"]) for x in got] == [(24, 3), (24, 4)]


def _decide(tmp_path, cols, page=1):
    d = tmp_path / "v" / "char_decide"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"p{page:04d}.json").write_text(json.dumps({"char_decide": {"columns": cols}}), encoding="utf-8")
    return tmp_path / "v"


def test_rejected_columns_no_page_cell_floor_and_cut_banxin_not_exempt(tmp_path):
    """四层守恒监控 P0：去掉「整页≥60 格」和「版心二字一刀切」两个盲区。稀疏页（3 格）的被拒列也报；
    第一步判的版心列豁免，切字兜底判的版心列（没判出类型）不豁免；声明的非正文页跳过。"""
    ch = [{"id": "x"}] * 3
    cols = [{"col": 1, "chars": ch}, {"col": 2, "chars": [], "error": "未过交接闸: non_body_column：假竖线劈列"},
            {"col": 3, "chars": [], "error": "未过交接闸: non_body_column：Step1 判定本列位是版心，非正文"},
            {"col": 4, "chars": [], "error": "未过交接闸: non_body_column：第一步没判出类型，切字兜底判定本列位是版心，非正文"},
            {"col": 5, "chars": []}]
    d = _decide(tmp_path, cols)
    assert [x["列"] for x in PL.rejected_columns(d)] == [2, 4]
    assert PL.rejected_columns(d, nonbody={"1": "table"}) == []


def test_verdict_line_reports_uncovered_cols_and_blocks_only_in_block_mode():
    cl = {"mode": "warn", "uncovered_cols": [{"页": 24, "列": 3, "原因": "split", "墨": 0.11}], "interior_zero_cols": []}
    s = {"book": "13", "pack_got": "P", "main": "M", "pass": True,
         "gate": {"blocked": False, "n_regress": 0, "n_bad_pages": 0, "n_known": 0},
         "premain": {"hits": 0, "cols": 0, "pass": True}, "pending": {"total": 0, "cells": 10, "by_layer": {}},
         "page_leak": {"block": [], "warn": [], "col_leak": cl}}
    assert "⚠有墨 0 格列 1 列（页:列 24:3；原因 split）" in RC.verdict_line(s)
    assert not RC._col_leak_blocks(s["page_leak"])
    assert RC._col_leak_blocks({"col_leak": {**cl, "mode": "block"}})
