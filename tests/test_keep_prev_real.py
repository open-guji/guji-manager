"""导出最后一道护书文真字（史記 38 册 113:6:8 u26833、51:3:21a u11161、49:1:8 u10523 瀄）。"""
from guji_manager.output.keep_prev_real import keep_prev_real


def _doc(cells):
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}


PREV = _doc([{"a": "113:6:8", "u": 26833, "c": "甲"}, {"a": "51:3:21a", "u": 11161, "c": "乙"}, {"a": "49:1:8", "u": 10523, "c": "瀄"},
             {"a": "9:9:9", "u": 1, "c": "丙"}, {"a": "9:9:8", "u": 2, "c": "□"}])


def _new():
    return _doc([{"a": "113:6:8", "u": 26833, "c": "□"}, {"a": "51:3:21a", "u": 11161, "c": "□", "fig": "f1"},
                 {"a": "49:1:8", "u": 10523, "c": "□"}, {"a": "9:9:9", "u": 1, "c": "丙"}, {"a": "9:9:8", "u": 2, "c": "□"}])


def test_three_cells_kept():
    n = _new()
    fig = {"figures": [{"id": "f1"}]}
    got = keep_prev_real(n, PREV, fig_doc=fig)
    assert {x["u"] for x in got} == {26833, 11161, 10523}
    cs = {c["a"]: c for c in n["pages"][0]["columns"][0]["cells"]}
    assert cs["113:6:8"]["c"] == "甲" and cs["49:1:8"]["c"] == "瀄" and cs["51:3:21a"]["c"] == "乙" and "fig" not in cs["51:3:21a"]
    assert fig["figures"] == []
    assert cs["9:9:8"]["c"] == "□"                      # 书文本来就是 □，不动


def test_allowed_cells_and_us_exempt():
    n = _new()
    got = keep_prev_real(n, PREV, allowed_cells={"51:3:21a"}, allowed_us={10523})
    assert {x["u"] for x in got} == {26833}
    cs = {c["a"]: c for c in n["pages"][0]["columns"][0]["cells"]}
    assert cs["51:3:21a"]["c"] == "□" and cs["49:1:8"]["c"] == "□"


def test_first_issue_no_prev_and_pua_kept():
    assert keep_prev_real(_new(), None) == []
    prev = _doc([{"a": "7:1:1", "u": 12862, "c": "\U0010C000"}])
    n = _doc([{"a": "7:1:1", "u": 12862, "c": "□"}])
    assert keep_prev_real(n, prev)[0]["old"] == "\U0010C000"


def test_described_cell_reported_via_returned_list():
    n = _doc([{"a": "51:3:21a", "u": 11161, "c": "□", "unk": "x"}])
    got = keep_prev_real(n, PREV)
    assert got and got[0]["a"] == "51:3:21a" and got[0]["new"] == "□[认不出]"
