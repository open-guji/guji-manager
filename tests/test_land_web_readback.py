import json
from pathlib import Path
from guji_manager.land_web import readback_counts, readback_text


def test_counts_balance_and_unaccounted():
    r = readback_counts(101, 0, 24, {"有更晚的别的人裁": 4}, {"已有同字人裁（已落）": 73}, {})
    assert r["ok"] and r["unaccounted"] == 0
    r = readback_counts(115, 0, 24, {"x": 4}, {"y": 73}, {"夹注格(a/b)AI放行暂停": ["a"] * 14})
    assert r["ok"] and r["dropped_at_read"] == {"夹注格(a/b)AI放行暂停": 14}
    r = readback_counts(115, 0, 24, {"x": 4}, {"y": 73}, {})
    assert not r["ok"] and r["unaccounted"] == 14


def test_readback_text(tmp_path):
    d = tmp_path / "Book" / "x"
    d.mkdir(parents=True)
    doc = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "兩", "u": 1}, {"a": "1:1:2", "c": "雨", "u": 2}, {"a": "1:1:3", "c": "□", "u": 3, "lacuna": True}]}]}]}
    (d / "01.char.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    ed = [("1:1:1", "雨", "兩", "s"), ("1:1:2", "出", "兩", "s"), ("1:1:3", "x", "□", "s"), ("9:9:9", "", "山", "s")]
    r = readback_text(tmp_path, "Book/x", "01", ed, lambda a, b: a == b)
    assert r["n"] == 4 and r["ok"] == 2 and [b[0] for b in r["bad"]] == ["1:1:2", "9:9:9"]
