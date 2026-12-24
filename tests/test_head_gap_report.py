"""列首缺字统一汇报（close-check 2g／换包干跑共用）。"""
from guji_manager.ops import head_gap_report as HG
from guji_manager.ops import missing_columns as MC


def _doc(cols):
    return {"pages": [{"page": 1, "columns": [{"col": i + 1, "cells": [{"c": ch} for ch in col]} for i, col in enumerate(cols)]}]}


def test_unchecked_prints_unchecked_not_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    from guji_manager.ops import ref_corpus as RC
    monkeypatch.setattr(RC, "fetch_missing", lambda data, ws: False)
    r = HG.head_gap_check(_doc(["甲乙丙丁"]), "wsx", "1")
    assert r["checked"] is False
    line = HG.head_gap_line(r)
    assert "未核" in line and "不是 0" in line


def test_line_counts_and_suppressed():
    r = {"checked": True, "why": "", "n_gap": 2, "n_doubt": 1, "suppressed": {"列首留空": 3},
         "hits": [{"kind": "缺字", "next": (7, 2), "ref": "一"}, {"kind": "疑漏切", "next": (8, 1), "ref": "葬"}, {"kind": "缺字", "next": (9, 3), "ref": "春"}]}
    line = HG.head_gap_line(r)
    assert "缺字 2" in line and "疑漏切 1" in line and "列首留空3" in line and "7:2「一」" in line and line.startswith("⚠")
    assert "无" in HG.head_gap_line({**r, "suppressed": {}, "n_gap": 0, "n_doubt": 0, "hits": []})


def test_pack_char_doc_uses_admit_and_slot(tmp_path):
    import json
    d = tmp_path / "1" / "char_decide"
    d.mkdir(parents=True)
    (d / "p0003.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 2, "chars": [
        {"char": "乙", "admit": True, "slot": 2}, {"char": "甲", "admit": True, "slot": 1}, {"char": "丙", "admit": False, "slot": 3}]}]}}), encoding="utf-8")
    doc = HG.pack_char_doc(tmp_path, "1")
    assert doc == {"pages": [{"page": 3, "columns": [{"col": 2, "cells": [{"c": "甲"}, {"c": "乙"}, {"c": "□"}]}]}]}
    assert HG.pack_char_doc(tmp_path, "9") is None
