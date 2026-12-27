import json

from guji_manager.collect import collect_readback


def _char(tmp_path, cells):
    (tmp_path / "01.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": a, "c": c, "u": i + 1} for i, (a, c) in enumerate(cells)]}]}]}), encoding="utf-8")


def test_balanced_and_text_ok(tmp_path):
    _char(tmp_path, [("1:1:1", "甲"), ("1:1:2", "乙")])
    plan = {"apply": [("1:1:1", "壬", "甲", "票/1")], "already": [("1:1:2", "乙", "乙", "票/2")], "layout": [], "fig": [], "missing": [], "ai_keep": []}
    r = collect_readback(tmp_path, "01", plan, {"1:1:1": ("甲", "票"), "1:1:2": ("乙", "票")}, lambda p, q: p == q)
    assert r["balanced"] and r["text"] == {"n": 1, "ok": 1, "bad": []}


def test_lost_cell_and_wrong_text_are_reported(tmp_path):
    _char(tmp_path, [("1:1:1", "甲")])
    plan = {"apply": [("1:1:1", "甲", "丙", "票/1")], "already": [], "layout": [], "fig": [], "missing": [], "ai_keep": []}
    r = collect_readback(tmp_path, "01", plan, {"1:1:1": ("丙", "票"), "1:1:9": ("丁", "票")}, lambda p, q: p == q)
    assert not r["balanced"] and r["unaccounted"] == 1          # 定字 2 格、计划只管到 1 格：丢了 1 格
    assert r["text"]["bad"] == [["1:1:1", "甲", "丙"]]          # 书文没落成


def test_missing_file_does_not_raise(tmp_path):
    r = collect_readback(tmp_path, "99", {"apply": [("1:1:1", "", "甲", "票")]}, {"1:1:1": ("甲", "票")}, lambda p, q: p == q)
    assert r["text"]["ok"] == 0 and r["text"]["bad"][0][0] == "读不到文件"
