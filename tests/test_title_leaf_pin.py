# -*- coding: utf-8 -*-
"""书名叶逐字框的格号次序（读序）：大字一行，小字右行 a／左行 b，嵌套 ba／bb；对不上形态退回 y 序。"""
from guji_manager.ops.title_leaf_pin import assign_slots
from guji_manager.seg_pin import lint_cells


def B(kind, cx, y0, w=100, h=110):
    return {"kind": kind, "x0": cx - w // 2, "x1": cx + w // 2, "y0": y0, "y1": y0 + h}


BIG = [B("big", 900, 200 + 250 * i, 200, 200) for i in range(6)]


def _check(cells):
    errs, _ = lint_cells(cells)
    assert errs == [], errs


def test_two_lines_a_b():          # 三国志 01 p1：史部（右）＋魏志卷一（左）
    small = [B("small", 1000, 1500), B("small", 1000, 1620),
             B("small", 880, 1500), B("small", 880, 1620), B("small", 880, 1740), B("small", 880, 1860)]
    cells, lay = assign_slots(BIG + small)
    assert lay == "a_b"
    assert [(c["slot"], c["sub"]) for c in cells if c["sub"]] == [(7, "a"), (8, "a"), (7, "b"), (8, "b"), (9, "b"), (10, "b")]
    assert [c["slot"] for c in cells if not c["sub"]] == [1, 2, 3, 4, 5, 6]
    _check(cells)


def test_two_lines_with_nested():  # 后汉书 06 p83：史部＋後漢書卷，下面再嵌套「七十九至／八十一」两行
    small = [B("small", 1000, 1500), B("small", 1000, 1620),
             B("small", 800, 1500), B("small", 800, 1620), B("small", 800, 1740),
             B("small", 845, 1900), B("small", 845, 2020), B("small", 755, 1900), B("small", 755, 2020)]
    cells, lay = assign_slots(BIG + small)
    assert lay == "a_b_nested"
    nest = [(c["slot"], c["sub"]) for c in cells if c["sub"] in ("ba", "bb")]
    assert nest == [(10, "ba"), (11, "ba"), (10, "bb"), (11, "bb")]
    _check(cells)


def test_fallback_to_y_order():    # 小字行数对不上：退回 y 序、全 char，仍过格式检查
    small = [B("small", 1000, 1500), B("small", 880, 1500), B("small", 760, 1500), B("small", 640, 1500)]
    cells, lay = assign_slots(BIG + small)
    assert "对不上" in lay and all(c["kind"] == "char" and c["sub"] is None for c in cells)
    assert [c["slot"] for c in cells] == list(range(1, 11))
    _check(cells)
