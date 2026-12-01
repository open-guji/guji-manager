"""收单落字（merge=False）：〓→字 时标点 pre_char／专名 text 随改（GM4 12-01，殿本 41 册 62:2:5 ANCHOR_MISS）。"""
from guji_manager.swap.booktext import _edited_cells, sync_check_chars


def _char(cs):
    return {"pages": [{"columns": [{"cells": [{"a": a, "c": c} for a, c in cs]}]}]}


def test_placeholder_to_char_follows():
    old = _char([("1:1:1", "甲"), ("1:1:2", "〓"), ("1:1:3", "丙")])
    new = _char([("1:1:1", "甲"), ("1:1:2", "洶"), ("1:1:3", "丙")])
    rows = [{"old": a, "new": a} for a in ("1:1:1", "1:1:2", "1:1:3")]
    cells = _edited_cells(old, new, rows)
    assert cells == {"1:1:2"}
    punct = {"punctuations": [{"anchor": "1:1:2", "pre_char": "〓", "mark": "。"},
                              {"anchor": "1:1:1", "pre_char": "甲", "mark": "，"}]}
    entity = {"entities": [{"id": "e1", "anchor": {"start": "1:1:1", "end": "1:1:2"}, "text": "甲〓"}]}
    slots = [(a, c) for a, c in [("1:1:1", "甲"), ("1:1:2", "〓"), ("1:1:3", "丙")]]
    r = sync_check_chars(slots, new, rows, cells, punct, entity)
    assert r["punct"] == 1 and r["entity"] == 1
    assert punct["punctuations"][0]["pre_char"] == "洶" and punct["punctuations"][1]["pre_char"] == "甲"
    assert entity["entities"][0]["text"] == "甲洶"


def test_unchanged_cells_not_listed():
    c = _char([("1:1:1", "甲")])
    assert _edited_cells(c, c, [{"old": "1:1:1", "new": "1:1:1"}]) == set()
