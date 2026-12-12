from guji_manager.swap.booktext import cell_table_by_u


def _ch(cells):
    return {"pages": [{"page": 4, "columns": [{"col": 6, "cells": cells}]}]}


def test_raised_cell_recut_is_paired():
    old = _ch([{"a": "4:6:1", "u": 400, "c": "聖"}, {"a": "4:6:2", "u": 401, "c": "祖"}])
    new = _ch([{"a": "4:6:-1", "u": 900, "c": "聖"}, {"a": "4:6:1", "u": 401, "c": "祖"}])
    rows = cell_table_by_u(old, new)
    kinds = {r["old"] or r["new"]: r["kind"] for r in rows}
    assert "删" not in kinds.values() and "新增" not in kinds.values()
    r = next(r for r in rows if r["old"] == "4:6:1" and r["oc"] == "聖")
    assert r["new"] == "4:6:-1" and r["note"].startswith("按u")


def test_different_char_not_paired():
    old = _ch([{"a": "4:6:1", "u": 400, "c": "聖"}])
    new = _ch([{"a": "4:6:-1", "u": 900, "c": "前"}])
    kinds = sorted(r["kind"] for r in cell_table_by_u(old, new))
    assert kinds == ["删", "新增"]
