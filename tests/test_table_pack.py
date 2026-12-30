"""流水线产物 → 表格包（``table_pack``）：坐标换左上原点、读序和小注照 ``table_order``、空行留住、注跨格接着算。"""
import pytest

from guji_manager import table_pack as P
from guji_manager.tables import TableError

CANVAS = {"id": "c", "seq": "0007", "width": 200, "height": 400}


def _chars(page, cells):
    """``cells``：``{(竖栏, 横栏): [短行的字数, …]}``；页图宽 100，字框 10×10。"""
    lay, cols = [], []
    for (row, tier), lines in cells.items():
        x = 10 * row
        lay.append({"at": [row, tier], "quad": [[x, 20 * tier], [x + 10, 20 * tier], [x + 10, 20 * tier + 20], [x, 20 * tier + 20]],
                    "lines": [{"line": i, "n": n, "kind": "main" if n else "blank"} for i, n in enumerate(lines, 1)]})
        for i, n in enumerate(lines, 1):
            col = 1_000_000 + row * 10_000 + tier * 100 + i
            if n:
                cols.append({"col": col, "chars": [{"id": f"11:{page}:{col}:{k}", "bbox_page": [x, 20 * tier + 10 * k, x + 10, 20 * tier + 10 * k + 10]} for k in range(1, n + 1)]})
    rows, tiers = max(r for r, _ in cells), max(t for _, t in cells)
    return {"table_layout": {"image_size": [100, 200], "tables": [{"tab": 1, "size": [rows, tiers], "cells": lay}]}, "table_char_index": {"columns": cols}}


def _order(page, said, cells=()):
    return {"table_order": {"cells": list(cells), "reads": [{"id": f"11:{page}:{k}", "char": c} for k, c in said.items()]}}


def test_boxes_lines_and_fallback_reading():
    chars = _chars(7, {(1, 1): [2, 0, 1]})
    match = {"glyph_match": {"columns": [{"chars": [{"id": "11:7:1010103:1", "char": None, "candidates": [["弟", 0.9]]}]}]}}
    char, cord, todo = P.page_pack(7, chars, _order(7, {"1010101:1": "周", "1010101:2": "公"}), match, CANVAS)
    assert [("".join(x["c"] for x in c["cells"]), c["pos"]) for c in char["columns"]] == [("周公", [1, 1, 1]), ("", [1, 1, 2]), ("弟", [1, 1, 3])]
    assert cord["cells"][0] == {"a": "7:1010101:1", "box": [160, 60, 20, 20]}         # 右上原点、宽 100 → 左上原点、宽 200
    assert cord["tables"][0]["cells"] == [{"at": [1, 1], "box": [160, 40, 20, 40]}] and todo == {"unread": [], "nobox": []}


def test_order_step_moves_lines_and_marks_notes():
    chars = _chars(7, {(1, 1): [1, 0, 2]})
    ids = {"1010101:1": "解", "1010103:1": "集", "1010103:2": "侯"}
    order = _order(7, ids, [{"tab": 1, "at": [1, 1], "lines": [{"ids": ["11:7:1010103:2"], "seg": 2}, {"ids": ["11:7:1010103:1", "11:7:1010101:1"], "note": 1}]}])
    char, cord, _ = P.page_pack(7, chars, order, None, CANVAS)
    got = [[(x["c"], x.get("lane"), x.get("seg")) for x in c["cells"]] for c in char["columns"]]
    assert [g for g in got if g] == [[("侯", None, 2)], [("集", "solo", None), ("解", "solo", None)]]
    assert {b["a"] for b in cord["cells"]} == {x["a"] for c in char["columns"] for x in c["cells"]}


def test_note_runs_on_into_the_next_strip():
    """上一竖栏同一横栏的注末了停在「索隱」上：下一页这一格接着是注；别的横栏不动。"""
    a = _chars(7, {(1, 1): [3], (1, 2): [1]})
    b = _chars(8, {(1, 1): [2], (1, 2): [1]})
    left = _order(7, {"1010101:1": "侯", "1010101:2": "索", "1010101:3": "隱", "1010201:1": "一"},
                  [{"tab": 1, "at": [1, 1], "lines": [{"ids": [f"11:7:1010101:{k}" for k in (1, 2, 3)], "note": 2}]}])
    right = _order(8, {"1010101:1": "縣", "1010101:2": "名", "1010201:1": "二"})
    defs = [{"id": "t11-1", "title": "表", "pages": [7, 9]}]
    char, _, rep = P.build("988x", "11", defs, {7: (a, left, None), 8: (b, right, None)}, {p: {**CANVAS} for p in (7, 8, 9)})
    lanes = {tuple(c["pos"][:2]): [x.get("lane") for x in c["cells"]] for c in char["pages"][1]["columns"]}
    assert lanes == {(1, 1): ["solo", "solo"], (1, 2): [None]} and rep["carried"] == ["8:1.1"] and rep["missing"] == [9]
    assert char["tables"] == [{"id": "t11-1", "title": "表", "row": "strip", "head": {"strips": 1, "tiers": 1}, "parts": [{"page": 7}, {"page": 8}]}]


def test_table_without_pages_is_refused():
    with pytest.raises(TableError):
        P.build("988x", "11", [{"id": "t", "title": "表", "pages": [1, 2]}], {}, {})


def test_unread_character_is_left_as_a_square():
    char, _, todo = P.page_pack(7, _chars(7, {(1, 1): [1]}), None, None, CANVAS)
    assert char["columns"][0]["cells"][0]["c"] == "□" and todo["unread"] == ["7:1010101:1"]


def _reads(page, rows):
    return {"table_order": {"cells": [], "reads": [{"id": f"11:{page}:{k}", "char": c, "gap": g, "same": s, **({"pin": True} if p else {})}
                                                  for k, (c, g, s, p) in rows.items()]}}


def test_release_only_confident_and_pinned_chars():
    chars = _chars(7, {(1, 1): [3], (1, 2): [1]})
    order = _reads(7, {"1010101:1": ("甲", 0.9, True, False), "1010101:2": ("乙", 0.1, True, False), "1010101:3": ("丙", 0.9, False, False),
                       "1010201:1": ("丁", 0.0, False, True)})
    char, _, todo = P.page_pack(7, chars, order, None, CANVAS, release=0.4)
    got = {c["pos"][:2][1]: [(x["c"], x.get("pending_reason")) for x in c["cells"]] for c in char["columns"]}
    assert got == {1: [("甲", None), ("乙", "table_unreviewed"), ("丙", "table_unreviewed")], 2: [("丁", None)]}
    assert todo["pending"] == ["7:1010101:2", "7:1010101:3"]
    old, _, t0 = P.page_pack(7, chars, order, None, CANVAS)                       # 不给 release：旧做法，认出什么写什么
    assert all("pending_reason" not in x for c in old["columns"] for x in c["cells"]) and "pending" not in t0


def test_unbound_pin_cell_is_all_pending_and_missing_read_is_pending():
    chars = _chars(7, {(1, 1): [1], (1, 2): [1]})
    chars["table_layout"]["unbound_pins"] = [{"event": "e", "at": [1, 1, 2], "why": "box_moved"}]
    order = _reads(7, {"1010101:1": ("甲", 0.9, True, False), "1010201:1": ("乙", 0.9, True, False)})
    char, _, _ = P.page_pack(7, chars, order, None, CANVAS, release=0.4)
    assert [x.get("pending_reason") for c in char["columns"] for x in c["cells"]] == [None, "table_unreviewed"]
    char, _, todo = P.page_pack(7, _chars(7, {(1, 1): [1]}), None, None, CANVAS, release=0.4)
    assert char["columns"][0]["cells"][0] == {"a": "7:1010101:1", "c": "□", "pending_reason": "table_unreviewed"} and todo["unread"] == todo["pending"]
