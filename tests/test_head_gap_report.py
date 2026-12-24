"""列首缺字统一汇报（close-check 2g／换包干跑共用）。"""
from guji_manager.ops import head_gap_report as HG
from guji_manager.ops import missing_columns as MC


def _doc(cols):
    return {"pages": [{"page": 1, "columns": [{"col": i + 1, "cells": [{"c": ch} for ch in col]} for i, col in enumerate(cols)]}]}


def test_unchecked_prints_unchecked_not_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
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
