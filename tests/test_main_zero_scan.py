import json
from pathlib import Path

from guji_manager.ops import main_zero_scan as M


def test_real_text_pages_skips_table_columns_and_blank(tmp_path):
    ws = "988gtestab"
    d = tmp_path / "Book" / "t" / "a" / "b" / ws / "default"
    d.mkdir(parents=True)
    (d / "01.char.json").write_text(json.dumps({"pages": [
        {"page": 1, "columns": [{"col": 1, "cells": [{"c": "天"}]}]},
        {"page": 2, "columns": [{"col": 1010101, "cells": [{"c": "表"}]}]},      # 表格列不算
        {"page": 3, "columns": [{"col": 1, "cells": [{"c": "□"}]}]}]}), encoding="utf-8")
    assert M.real_text_pages(str(tmp_path), ws, "1", {1, 2, 3}) == {1}


def test_classify_new_known_stale():
    from datetime import date
    known = {("b", "24", 154): {"说明": "等标 main", "日期": "2026-12-28", "负责人": "QTW"},
             ("b", "5", 2): {"说明": "x", "日期": "2026-12-01", "负责人": "SJ"}}
    rows = [("b", "024", "154"), ("b", "05", "2"), ("b", "07", "9")]
    new, ok, stale = M.classify(rows, known, today=date(2026, 12, 30))
    assert [r[:3] for r in new] == [("b", "07", "9")]
    assert [r[:3] for r in ok] == [("b", "024", "154")]
    assert [r[:3] for r in stale] == [("b", "05", "2")]


def test_book_text_real_char_with_unk_mark_counts_as_text():
    """书文里「真字＋unk 无法识别」的格是有字（史記 02 197:6:5b 𨸔），不能当没字。"""
    from guji_manager.ops import main_zero_scan as M
    import inspect
    assert 'x.get("unk")' not in inspect.getsource(M.real_text_pages)
