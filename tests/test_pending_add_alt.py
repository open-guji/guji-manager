# -*- coding: utf-8 -*-
"""pending add 手挂卡自动带 alt（取本机产物包 glyph_match 候选；GM4 12-06）。"""
import json

from guji_manager.cli_pending import _alt_from_products


def _mk(tmp_path, cands):
    d = tmp_path / "products" / "054" / "glyph_match"
    d.mkdir(parents=True)
    (d / "p0170.json").write_text(json.dumps({"glyph_match": {"columns": [{"chars": [
        {"id": "054:170:1:19b", "candidates": cands}]}]}}), encoding="utf-8")


def test_alt_from_products(tmp_path):
    _mk(tmp_path, [["字", 0.99], ["宇", 0.97], ["竽", 0.92]])
    alt = _alt_from_products(tmp_path, "054", "170:1:19b")
    assert [a["c"] for a in alt] == ["字", "宇", "竽"]
    assert alt[0]["p"] == "" and alt[1]["p"] == "字" and alt[1]["s"] == 0.97


def test_alt_missing_returns_none(tmp_path):
    assert _alt_from_products(tmp_path, "054", "170:1:19b") is None
    _mk(tmp_path, [])
    assert _alt_from_products(tmp_path, "054", "170:1:19b") is None
    assert _alt_from_products(tmp_path, "054", "171:1:1") is None
