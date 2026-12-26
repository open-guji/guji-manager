"""导出（from_pages_json）跳过账里登记过「重复格，已作废」的格（同 Ledger.dup_cells 的判断；GM2 12-26，脉经 5:33:4:4b）。"""
import pytest

from guji_manager.formats import guji_char_cord as cc


def _pj():
    cells = [{"a": "33:4:4a", "o": 0, "c": "甲", "box": [0, 0, 10, 10]},
             {"a": "33:4:4b", "o": 1, "c": "□", "box": [0, 12, 10, 10]},
             {"a": "33:4:5", "o": 2, "c": "乙", "box": [0, 24, 10, 10]}]
    return {"book": {"id": "b"}, "volume": 5, "n_chars": 3,
            "pages": [{"page": 33, "canvas": {"id": "c33", "width": 100, "height": 100}, "image": {"width": 100, "height": 100}, "columns": [{"n": 4, "runs": [{"o": [0, 3], "lane": "main"}]}], "cells": cells}]}


def test_dup_cell_skipped_with_registry():
    uids = {"map": {"33:4:4a": 1, "33:4:5": 2}, "u_max": 2, "u_retired": [{"u": 3, "gone": True}], "dup_cells": ["33:4:4b"]}
    files, rep = cc.from_pages_json(_pj(), uids=uids, chapter="005")
    cells = [c["a"] for col in files["005.char.json"]["pages"][0]["columns"] for c in col["cells"]]
    assert cells == ["33:4:4a", "33:4:5"] or cells == ["33:4:4a", "33:4:5"]
    assert rep["dup_skipped"] == ["33:4:4b"]


def test_missing_u_without_registry_still_stops():
    uids = {"map": {"33:4:4a": 1, "33:4:5": 2}, "u_max": 2, "u_retired": []}
    with pytest.raises(ValueError):
        cc.from_pages_json(_pj(), uids=uids, chapter="005")


def test_roundtrip_base_with_dummy_u_keeps_dup_cell():
    """往返自检用的「不跳过」那份：dup 格给占位 u（-1）、dup_cells 置空，char 里仍有这一格，生成的分行稿才与原稿 lines.md 对得上。"""
    uids = {"map": {"33:4:4a": 1, "33:4:4b": -1, "33:4:5": 2}, "u_max": 2, "u_retired": [], "dup_cells": []}
    files, rep = cc.from_pages_json(_pj(), uids=uids, chapter="005")
    cells = [c["a"] for col in files["005.char.json"]["pages"][0]["columns"] for c in col["cells"]]
    assert len(cells) == 3 and "dup_skipped" not in rep
