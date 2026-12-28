"""点名放行「真字→□」（GM2 12-26，史記 39:2 7:10）：旧字必须落在同列相邻新增格里。"""
from guji_manager import waive as _waive
from guji_manager.swap import booktext as bt


def _doc(cells):
    return {"pages": [{"page": 7, "columns": [{"col": 1, "cells": [{"a": a, "c": c, "u": u} for a, c, u in cells]}]}]}


def _run(old, new, blank_ok):
    rows = bt.cell_table_by_u(old, new)
    return bt.merge_chars(old, new, rows, blank_ok=blank_ok, backed_u={}, held_ruling={}), new


def test_blank_ok_allows_when_char_moved_to_adjacent_new_cell():
    old = _doc([("7:1:9", "第", 1), ("7:1:10", "十", 71)])
    new = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71), ("7:1:11", "十", None)])
    rep, _ = _run(old, new, {71: "参校本"})
    assert rep["blank_ok"] and new["pages"][0]["columns"][0]["cells"][1]["c"] == "□"


def test_blank_ok_refuses_when_char_not_moved_or_not_named():
    old = _doc([("7:1:9", "第", 1), ("7:1:10", "十", 71)])
    new = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71), ("7:1:11", "八", None)])
    rep, _ = _run(old, new, {71: "参校本"})
    assert not rep.get("blank_ok") and new["pages"][0]["columns"][0]["cells"][1]["c"] == "十"
    new2 = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71), ("7:1:11", "十", None)])
    rep2, _ = _run(old, new2, {99: "x"})
    assert not rep2.get("blank_ok") and new2["pages"][0]["columns"][0]["cells"][1]["c"] == "十"


def test_blank_ok_list_parses(monkeypatch, tmp_path):
    from tests import blank_table_helper as BT
    BT.make(monkeypatch, tmp_path, [("ws1", "07", 71, "生效"), ("ws1", "07", 5, "生效")])
    _waive.grant(monkeypatch, "swap_blank_ok", "ws1:07:71=参校本;ws1:07:5=;ws1:07:x=y;71=只写u拒绝")
    assert bt.blank_ok_list({"ws1"}, "7") == {71: "参校本"}
    assert bt.blank_ok_list({"ws1"}, "08") == {}          # 别册同号 u 不放行
    assert bt.blank_ok_list({"ws2"}, "07") == {}          # 别书同号 u 不放行
    assert bt.blank_ok_list(None, None) == {}             # 读不出归属不放行


def test_blank_ok_reports_skipped_named_cell():
    old = _doc([("7:1:9", "第", 1), ("7:1:10", "十", 71)])
    new = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71), ("7:1:11", "八", None)])
    rep, _ = _run(old, new, {71: "参校本"})
    assert any("没放行" in r[3] for r in rep["blank_ok_skip"])


def test_unk_vote_keeps_book_text_real_char():
    """书文是真字（没有 unk）、新包这格最新一票是「认不出」（没写描述）：换包后仍是书文字，不变 □、不带 unk、不被别的字覆盖（GM4 12-28）。"""
    old = _doc([("7:1:9", "第", 1), ("7:1:10", "𨸔", 71)])
    new = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71)])
    new["pages"][0]["columns"][0]["cells"][1]["unk"] = "无法识别"
    rep, _ = _run(old, new, None)
    cell = new["pages"][0]["columns"][0]["cells"][1]
    assert cell["c"] == "𨸔" and "unk" not in cell and rep["unk_real_kept"][0][0] == "7:1:10"


def test_unk_vote_with_description_or_allowed_blank_stays_unk(monkeypatch):
    old = _doc([("7:1:9", "第", 1), ("7:1:10", "𨸔", 71)])
    new = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71)])
    new["pages"][0]["columns"][0]["cells"][1]["unk"] = "左王右旦"          # 用户写了部件描述：照用户的终态
    rep, _ = _run(old, new, None)
    assert new["pages"][0]["columns"][0]["cells"][1].get("unk") == "左王右旦" and not rep.get("unk_real_kept")
    new2 = _doc([("7:1:9", "第", 1), ("7:1:10", "□", 71)])
    new2["pages"][0]["columns"][0]["cells"][1]["unk"] = "无法识别"
    rep2, _ = _run(old, new2, {71: "允许变空表点名"})                      # 进了允许变空表的 u：不护
    assert new2["pages"][0]["columns"][0]["cells"][1].get("unk") == "无法识别" and not rep2.get("unk_real_kept")
