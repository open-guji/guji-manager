from guji_manager.swap import booktext as B


def _nc(cells, page=12):
    return {"pages": [{"page": page, "columns": [{"cells": [{"a": a, "c": c, "u": u} for a, c, u in cells]}]}]}


def _add(a, c):
    return dict(old="", new=a, oc="", nc=c, kind="新增", note="u")


def test_moved_into_adjacent_same_char_auto_ok_else_orphan():
    new = _nc([("12:4:20", "隂", 2319), ("12:4:21", "氣", 2320), ("12:9:9", "言", 2318)])
    rows = [
        _add("12:4:20", "隂"), _add("12:4:21", "氣"), _add("12:9:9", "言"),
        dict(old="12:5:20b", new="", oc="隂", kind="删", note="u2325 并入 u2319", u=2325),
        dict(old="12:5:19b", new="", oc="一", kind="删", note="u2324 并入 u2318", u=2324),
        dict(old="12:5:21b", new="", oc="氣", kind="删", note="u2326 并入 u2320", u=2326),
    ]
    moved = []
    out = B.orphan_cells(rows, None, new, moved)
    assert out == ["12:5:19b「一」"] and len(moved) == 2


def test_window_move_needs_same_page_string_or_flag(monkeypatch):
    new = _nc([("12:4:3", "之", 1), ("12:4:8", "也", 3)])
    rows = [_add("12:4:3", "之"), _add("12:4:8", "也"), dict(old="12:5:3", new="", oc="之", kind="删", note="u8 删掉", u=8)]
    assert B.orphan_cells(rows, None, new, []) == ["12:5:3「之」"]      # 缺省不认
    monkeypatch.setattr(B, "_WINDOW_MOVE_AUTO", True)
    m = []
    assert B.orphan_cells(rows, None, new, m) == [] and len(m) == 1


def test_window_move_auto_when_page_string_identical():
    new = _nc([("12:4:3", "之", 1), ("12:4:4", "也", 2)])
    rows = [dict(old="12:5:3", new="12:4:4", oc="也", nc="也", kind="改号", note="按u"),
            dict(old="12:5:2", new="", oc="之", kind="删", note="u8 删掉", u=8),
            _add("12:4:3", "之")]
    # 旧页「之也」＝新页「之也」按列行序：整页字序列相同 → 认
    m = []
    assert B.orphan_cells(rows, None, new, m) == [] and len(m) == 1


def test_two_old_cells_into_same_new_cell_second_stops():
    new = _nc([("16:6:6", "一", 50), ("16:6:9", "一", 51), ("16:6:20", "一", 52), ("16:6:21", "一", 53)], 16)
    rows = [
        dict(old="16:7:5b", new="", oc="一", kind="删", note="u8 并入 u50", u=8),
        dict(old="16:7:6b", new="", oc="一", kind="删", note="u9 并入 u50", u=9),
        dict(old="16:7:6", new="16:6:9", oc="一", nc="一", kind="改号", note="按u"),
        dict(old="16:7:7", new="16:6:20", oc="一", nc="一", kind="改号", note="按u"),
        dict(old="16:5:1", new="16:6:6", oc="甲", nc="一", kind="改号", note="按u"),
        _add("16:6:21", "一"),
    ]
    moved = []
    out = B.orphan_cells(rows, None, new, moved)
    assert len(moved) == 1 and len(out) == 1


def test_fewer_in_new_page_not_auto():
    new = _nc([("16:6:6", "一", 50)], 16)
    rows = [dict(old="16:7:5b", new="", oc="一", kind="删", note="u8 并入 u50", u=8),
            dict(old="16:7:7", new="16:6:6", oc="一", nc="一", kind="改号", note="按u")]
    moved = []
    assert B.orphan_cells(rows, None, new, moved) == ["16:7:5b「一」"] and not moved


def test_two_same_char_halves_merged_into_one_cell_stops():
    new = _nc([("147:9:9a", "一", 7)], 147)
    rows = [dict(old="147:9:9a", new="147:9:9a", oc="一", nc="一", kind="同格", note="按u"),
            dict(old="147:9:9b", new="", oc="一", kind="删", note="u8 并入 u7", u=8),
            _add("147:9:1", "一")]
    moved = []
    assert B.orphan_cells(rows, None, new, moved) == ["147:9:9b「一」"] and not moved
