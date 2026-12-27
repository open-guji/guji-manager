"""两半并一字检查（GM2 12-26，汉书 18:2：土＋心→志、亡＋吕→言）。"""
from guji_manager import waive as _waive
from guji_manager.swap import booktext as bt


def _doc(cells):
    return {"pages": [{"page": 2, "columns": [{"col": 5, "cells": [{"a": a, "c": c, "u": u} for a, c, u in cells]}]}]}


def test_half_pairs_lists_kept_half_and_ignores_fixed(monkeypatch):
    old = _doc([("2:5:3", "土", 88), ("2:5:4", "心", 89), ("2:5:5", "第", 90)])
    pack = _doc([("2:5:3", "志", 88), ("2:5:4", "第", 90)])
    rows = bt.cell_table_by_u(old, pack)
    kept = _doc([("2:5:3", "土", 88), ("2:5:4", "第", 90)])      # 书文有实字保书文：土
    hp = bt.half_pairs(rows, kept)
    assert [(h["cell"], h["old_c"], h["target_c"], h["pack_c"]) for h in hp] == [("2:5:4", "心", "土", "志")]
    fixed = _doc([("2:5:3", "志", 88), ("2:5:4", "第", 90)])     # 书线已改成整字
    assert bt.half_pairs(rows, fixed) == []
    _waive.grant(monkeypatch, "swap_half_ok", "2:5:4=书线定整字志")
    assert bt.half_allow() == {"2:5:4": "书线定整字志"}


def test_half_pairs_ignores_blank_deleted_and_same_char():
    old = _doc([("2:5:3", "土", 88), ("2:5:4", "□", 89), ("2:5:5", "第", 90)])
    pack = _doc([("2:5:3", "志", 88), ("2:5:4", "第", 90)])
    rows = bt.cell_table_by_u(old, pack)
    kept = _doc([("2:5:3", "土", 88), ("2:5:4", "第", 90)])
    assert bt.half_pairs(rows, kept) == []                           # 删的是 □，不是半边字


def test_pending_empty_problem_blocks_unless_waived(monkeypatch):
    _waive.revoke(monkeypatch, "swap_pending_empty_ok")
    assert "待审条目 0 条" in bt.pending_empty_problem()
    _waive.grant(monkeypatch, "swap_pending_empty_ok", "本册确无待审")
    assert bt.pending_empty_problem() is None
    assert bt.pending_empty_note({}) and bt.pending_empty_note({"2:1:1": {}}) is None
