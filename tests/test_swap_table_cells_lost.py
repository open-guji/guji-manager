"""换包：书文里的表格格（col≥100000）不在新包里就停，不当删格（12-28 史記 08–14 表格格）。"""
from guji_manager import tables as T
from guji_manager.swap.booktext import table_cells_lost


def _doc(cols):
    return {"pages": [{"page": 5, "columns": cols}]}


def _col(n, a_cells, **kw):
    return {"col": n, **kw, "cells": [{"a": f"5:{n}:{i}", "u": u, "c": c} for i, (u, c) in enumerate(a_cells, 1)]}


def test_plain_big_col_cells_not_in_new_are_reported():
    old = _doc([_col(3, [(1, "天")]), _col(1010101, [(50, "甲"), (51, "乙")])])
    new = _doc([_col(3, [(1, "天")])])
    assert table_cells_lost(old, new) == ["5:1010101:1", "5:1010101:2"]


def test_nothing_lost_when_new_has_them_or_none_in_old():
    old = _doc([_col(3, [(1, "天")]), _col(1010101, [(50, "甲")])])
    assert table_cells_lost(old, old) == []
    assert table_cells_lost(_doc([_col(3, [(1, "天")])]), _doc([_col(3, [(1, "地")])])) == []


def test_kind_table_carried_is_not_lost():
    old = _doc([_col(3, [(1, "天")]), _col(1000000 + 10100 + 1, [(50, "甲")], kind="table", tab=1, pos=[1, 1, 1])])
    old["pages"][0]["tables"] = [{"tab": 1, "rows": 1, "cols": 1}]
    new = _doc([_col(3, [(1, "天")])])
    T.carry_char(old, new)
    assert table_cells_lost(old, new) == []
