from guji_manager.swap import booktext as B


def _nc(cells):
    return {"pages": [{"page": 12, "columns": [{"cells": [{"a": a, "c": c, "u": u} for a, c, u in cells]}]}]}


def test_moved_into_adjacent_same_char_auto_ok_else_orphan():
    new = _nc([("12:4:20", "隂", 2319), ("12:4:21", "氣", 2320), ("12:9:9", "言", 2318)])
    rows = [
        dict(old="12:5:20b", new="", oc="隂", kind="删", note="u2325 并入 u2319", u=2325),
        dict(old="12:5:19b", new="", oc="一", kind="删", note="u2324 并入 u2318", u=2324),
        dict(old="12:5:21b", new="", oc="氣", kind="删", note="u2326 并入 u2320", u=2326),
    ]
    moved = []
    out = B.orphan_cells(rows, None, new, moved)
    assert out == ["12:5:19b「一」"] and len(moved) == 2


def test_one_to_one_new_cell_absorbs_only_one_old(monkeypatch):
    monkeypatch.setattr(B, "_WINDOW_MOVE_AUTO", True)
    # 旧页 5 列有两个「之」被删；新页邻列只新增了一个「之」→ 只抵一个，另一个仍停（常用字附近有同字不算挪位）
    new = {"pages": [{"page": 12, "columns": [{"cells": [{"a": "12:4:3", "c": "之", "u": 1}, {"a": "12:4:9", "c": "之", "u": 2}]}]}]}
    rows = [
        dict(old="", new="12:4:3", oc="", nc="之", kind="新增", note="u1"),
        dict(old="12:5:3", new="", oc="之", kind="删", note="u8 删掉", u=8),
        dict(old="12:5:7", new="", oc="之", kind="删", note="u9 删掉", u=9),
        dict(old="12:4:9", new="12:4:9", oc="之", nc="之", kind="同格", note="按u"),
    ]
    moved = []
    out = B.orphan_cells(rows, None, new, moved)
    assert len(moved) == 1 and len(out) == 1


def test_window_move_off_by_default():
    new = {"pages": [{"page": 12, "columns": [{"cells": [{"a": "12:4:3", "c": "之", "u": 1}]}]}]}
    rows = [dict(old="", new="12:4:3", oc="", nc="之", kind="新增", note="u1"),
            dict(old="12:5:3", new="", oc="之", kind="删", note="u8 删掉", u=8)]
    assert B.orphan_cells(rows, None, new, []) == ["12:5:3「之」"]
