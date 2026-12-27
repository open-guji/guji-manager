from guji_manager import waive as _waive
from guji_manager.swap import u_loss_gate as G


def ch(cells, ret=None, page=1):
    d = {"pages": [{"page": page, "columns": [{"cells": [{"a": a, "c": "字", "u": u} for a, u in cells]}]}]}
    if ret:
        d["u_retired"] = ret
    return d


def test_same_numbers_pass(monkeypatch):
    _waive.revoke(monkeypatch, "swap_u_loss_waive")
    why, rows = G.block(ch([("1:1:1", 5), ("1:1:2", 6)]), ch([("1:1:1", 5), ("1:1:2", 6), ("1:1:3", 7)]))
    assert why is None and rows == []


def test_shifted_cell_with_same_u_passes():
    assert G.lost_cells(ch([("1:1:1", 5)]), ch([("1:1:2", 5)])) == []


def test_ledger_gave_other_number_blocks(monkeypatch):
    _waive.revoke(monkeypatch, "swap_u_loss_waive")
    why, rows = G.block(ch([("1:1:1", 5)]), ch([("1:1:1", 9)], ret=[{"u": 5, "gone": True}]))
    assert why and "改公开号" in why and rows[0][2] == 5 and rows[0][3] == 9 and "账给了别号" in rows[0][4] and "gone" in rows[0][4]


def test_no_number_on_cell_and_into(monkeypatch):
    _waive.revoke(monkeypatch, "swap_u_loss_waive")
    rows = G.lost_cells(ch([("1:1:1", 5)]), ch([("1:1:2", 9)], ret=[{"u": 5, "into": 9}]))
    assert rows[0][3] == "" and "没有号" in rows[0][4] and "into" in rows[0][4]


def test_already_retired_in_old_and_missing_page_ignored():
    old = ch([("1:1:1", 5), ("2:1:1", 6)])
    old["u_retired"] = [{"u": 5, "gone": True}]
    assert G.lost_cells(old, ch([("1:1:1", 9)])) == []      # 5 旧书文已作废；6 在第 2 页，新包没有这页（归 page_drop_block）


def test_waive(monkeypatch):
    _waive.grant(monkeypatch, "swap_u_loss_waive", "已逐页看图")
    why, rows = G.block(ch([("1:1:1", 5)]), ch([("1:1:1", 9)]))
    assert why is None and len(rows) == 1
