"""表册页待录清单（ops/table_todo.py）：声明表页里书文没有真字的页；有真字的剔掉；册文件读不到按没字算并标出。"""
from guji_manager.ops import table_todo as T


def _page(n, chars):
    return {"page": n, "columns": [{"col": 1, "cells": [{"a": f"{n}:1:{i + 1}", "c": c, **({"lacuna": True} if c == "□" else {})} for i, c in enumerate(chars)]}]}


def test_expand_and_declared():
    assert T.expand(["6-8", 10, "12,14-15"]) == {6, 7, 8, 10, 12, 14, 15}
    assert T.declared_table_pages({"page_kinds": {"table": ["1-3", "5"], "table_cols": {"41": ["1-7"]}}}) == {1, 2, 3, 5}
    assert T.declared_table_pages({}) == set()


def test_real_text_vs_lacuna_and_empty():
    assert not T.has_real_text({"page": 1, "columns": []})
    assert not T.has_real_text(_page(2, ["□", "□"]))
    assert T.has_real_text(_page(3, ["□", "一"]))


def test_plan_vol_drops_pages_with_text_and_flags_missing_file():
    y = {"page_kinds": {"table": ["1-4"]}}
    r = T.plan_vol(y, {1: _page(1, []), 2: _page(2, ["字"]), 3: _page(3, ["□"])})
    assert r["todo"] == [1, 3, 4] and r["with_text"] == [2] and not r["no_text_file"]
    r = T.plan_vol(y, None)
    assert r["todo"] == [1, 2, 3, 4] and r["no_text_file"]


def test_excluded_pages_from_file(tmp_path):
    f = tmp_path / "ex.json"
    f.write_text('{"tb": {"10": {"96": "图上有真字", "99": "不在声明里"}}}', encoding="utf-8")
    ex = T.excluded_pages("tb", "10", f)
    assert ex == {96: "图上有真字", 99: "不在声明里"} and T.excluded_pages("tb", "11", f) == {} and T.excluded_pages("tb", "10", tmp_path / "none.json") == {}
    r = T.plan_vol({"page_kinds": {"table": ["95-97"]}}, {}, ex)
    assert r["todo"] == [95, 97] and r["excluded"] == [96]
