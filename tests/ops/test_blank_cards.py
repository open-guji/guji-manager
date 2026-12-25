from guji_manager.ops import blank_cards as BC


def _doc():
    cells = [{"a": "1:1:1", "c": "□", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2}, {"a": "1:1:3", "c": "□", "u": 3},
             {"a": "1:1:4", "c": "□", "u": 4, "fig": ""}, {"a": "1:1:5", "c": "字", "u": 5}, {"a": "1:1:6", "c": "□", "u": 6},
             {"a": "1:1:7", "c": "□", "u": 7}]
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}


def test_classify_and_commands():
    it = {"a": {"id": "a", "cell": "1:1:1", "state": "open", "u": 1},
          "b": {"id": "b", "cell": "9:9:9", "state": "open", "u": 2},       # 同 u 卡格号错
          "c": {"id": "c", "cell": "1:1:6", "state": "closed", "u": 6},     # 机器关卡
          "d": {"id": "d", "cell": "1:1:7", "state": "resolved", "u": 7}}
    pack = {"1:1:3": {"char": "甲", "admit": False, "reason": "ref_none_solo"}, "1:1:6": {"char": "乙", "admit": True, "reason": None}}
    rows = {r["cell"]: r for r in BC.classify(_doc(), it, pack)}
    assert rows["1:1:1"]["cls"] == "有卡" and rows["1:1:2"]["cls"] == "卡格号错" and rows["1:1:4"]["cls"] == "标记"
    assert rows["1:1:3"]["cls"] == "无卡" and rows["1:1:3"]["hist"] == "从无卡" and rows["1:1:3"]["reason"] == "ref_none_solo"
    assert rows["1:1:6"]["hist"] == "机器关卡" and rows["1:1:6"]["sub"].startswith("包已放行")
    assert rows["1:1:7"]["cls"] == "已落定"
    cmds = BC.commands(list(rows.values()), "01")
    assert len(cmds) == 1 and "1:1:3" in cmds[0] and "--reason ref_none_solo" in cmds[0]


def test_tail_check_marks_unfinished(tmp_path, monkeypatch):
    import json
    from guji_manager.review import pending_items as P
    doc = tmp_path / "c.json"
    doc.write_text(json.dumps(_doc()), encoding="utf-8")

    class S:
        items = {"a": {"id": "a", "cell": "1:1:1", "state": "open", "u": 1}}
    from guji_manager.datastore import workcopy
    monkeypatch.setattr(workcopy, "data_dir", lambda ws: ws)
    monkeypatch.setattr(P.ItemStore, "open", classmethod(lambda cls, *a, **k: S()))
    r = BC.tail_check(tmp_path, "t", "01", doc)
    assert r["done"] is False and r["n_missing"] >= 1
    assert BC.tail_check(tmp_path, "t", "01", tmp_path / "none.json")["done"] is False
