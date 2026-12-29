from types import SimpleNamespace

from guji_manager.ops.book_lack import check_vol
from guji_manager.ops.uid_book_diff import lack_records


def _led(line):
    return SimpleNamespace(lines=[line])


def _line(cells, *, page=3, boxes=True):
    """cells＝[(格号, u, 字, 框)]"""
    return {"page": page, "map": {a: u for a, u, _, _ in cells}, "chars": {a: c for a, _, c, _ in cells},
            **({"boxes": {a: b for a, _, _, b in cells}} if boxes else {})}


def _book(rows, page=3):
    """rows＝[(u, 框)]"""
    char = {"pages": [{"page": page, "columns": [{"cells": [{"a": f"{page}:1:{i}", "u": u} for i, (u, _) in enumerate(rows, 1)]}]}]}
    cord = {"pages": [{"page": page, "cells": [{"box": b} for _, b in rows]}]}
    return char, cord


def _col(n, x=100):
    return [(f"v:3:1:{i}", i, "字", [x, 100 * i, 80, 80]) for i in range(1, n + 1)]


def test_missing_bottom_rows_reported():
    cells = _col(14)
    char, cord = _book([(u, b) for _, u, _, b in cells[:12]])
    r = check_vol(_led(_line(cells)), char, cord)
    assert r == [{"page": 3, "kind": "lack", "n": 2, "eg": ["3:1:13字", "3:1:14字"]}]
    recs = lack_records("ws", "1", r, "t", "dev")
    assert [(x["tag"].rsplit(".", 1)[1], x["value"]) for x in recs] == [("BOOK_LACK_CELLS", 2), ("BOOK_LACK_PAGES", 1), ("BOOK_FRAME_PAGES", 0)]


def test_renumber_and_blank_not_reported():
    cells = _col(12)
    renum = [(f"v:3:1:{i - 2}", u, c, b) for i, (_, u, c, b) in enumerate(cells, 1)]     # 同框同字，只差格号
    junk = [("v:3:1:30", 30, "", [100, 3000, 80, 80]), ("v:3:1:31", 31, "一", [100, 3200, 80, 80])]
    char, cord = _book([(u, b) for _, u, _, b in cells])
    assert check_vol(_led(_line(renum + junk)), char, cord) == []


def test_frame_mismatch_and_no_boxes():
    cells = _col(12)
    char, cord = _book([(100 + u, [b[0] + 600, b[1], b[2], b[3]]) for _, u, _, b in cells])
    assert [x["kind"] for x in check_vol(_led(_line(cells)), char, cord)] == ["frame"]
    assert [x["kind"] for x in check_vol(_led(_line(cells, boxes=False)), char, cord)] == ["nobox"]
    assert check_vol(_led(_line(cells)), char, cord, skip={3}) == []
