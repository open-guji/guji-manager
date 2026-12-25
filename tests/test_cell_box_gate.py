"""GUJI-884 刻例入库写入闸：字块图的框与书文现行格框 IoU≥0.5 才放行，并返回 u；册读不到＝未核；整批多数不符整批拒。"""
import json

from guji_manager import cell_box_gate as G
from guji_manager.cell_at import Vol


def _loader(cells, width=1000):
    char = {"u_max": 9, "pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "u": u, "c": "字"} for a, (u, _b) in cells.items()]}]}]}
    cord = {"pages": [{"page": 1, "image": {"width": width, "sha256": "x"}, "producers": {"cv": {"rev": "r"}},
                       "cells": [{"a": a, "box": b} for a, (_u, b) in cells.items()]}]}
    return lambda bid, vol, kind: char if kind == "char" else cord


def _pack_box(cord_box, width=1000):
    x, y, w, h = cord_box           # cord [x,y,w,h]（以页宽右缘起算）→ 产物 bbox_page [x0,y0,x1,y1]（x 反向）
    return [width - (x + w), y, width - x, y + h]


def test_gate_ok_returns_u_and_rejects_neighbor_box():
    cells = {"1:1:1": (100, [100, 100, 80, 80]), "1:1:2": (101, [100, 200, 80, 80])}
    v = Vol("bid", "01", _loader(cells))
    g = G.check_cell(v, "1:1:1", _pack_box([100, 100, 80, 80]))
    assert g["结论"] == "一致" and g["u"] == 100 and g["iou"] >= 0.99
    bad = G.check_cell(v, "1:1:1", _pack_box([100, 200, 80, 80]))             # 字块图其实是隔壁格的框
    assert bad["结论"] == "不符" and bad["u"] == 100 and bad["iou"] < G.IOU_MIN


def test_gate_missing_cell_no_box_and_no_book_text():
    v = Vol("bid", "01", _loader({"1:1:1": (100, [100, 100, 80, 80])}))
    assert G.check_cell(v, "1:9:9", [0, 0, 1, 1])["结论"] == "不符"        # 书文里没有这一格址
    assert G.check_cell(v, "1:1:1", None)["结论"] == "不符"                  # 取不到字块图的框
    none = Vol("bid", "99", lambda *a: None)
    assert G.check_cell(none, "1:1:1", [0, 0, 1, 1])["结论"] == "未核"       # 册读不到：环境缺件，不当错


def test_batch_bad_majority():
    assert G.batch_bad(10, 6) and not G.batch_bad(10, 5) and not G.batch_bad(5, 5)   # 不足 6 格不整批拒


def test_pack_box_reads_alt_columns(tmp_path):
    d = tmp_path / "cell_shrink"
    d.mkdir()
    (d / "p0001.json").write_text(json.dumps({"cell_shrink": {"char_index": {
        "columns": [{"col": 1, "chars": [{"slot": 2, "bbox_page": [1, 1, 2, 2]}]}]}}}), encoding="utf-8")
    assert G.pack_box(tmp_path, 1, 1, 2) == [1, 1, 2, 2] and G.pack_box(tmp_path, 1, 1, 3) is None and G.pack_box(tmp_path, 2, 1, 2) is None


def test_find_cell_by_box_unique_and_ambiguous():
    cells = {"1:1:1": (100, [100, 100, 80, 80]), "1:1:2": (101, [100, 200, 80, 80])}
    v = Vol("bid", "01", _loader(cells))
    assert G.find_cell_by_box(v, 1, _pack_box([100, 200, 80, 80])) == "1:1:2"        # 框落在隔壁格：找得到真格
    assert G.find_cell_by_box(v, 1, _pack_box([100, 400, 80, 80])) is None            # 同页没有对得上的格
    assert G.find_cell_by_box(v, 2, _pack_box([100, 100, 80, 80])) is None            # 别的页不找
    dup = {"1:1:1": (100, [100, 100, 80, 80]), "1:1:2": (101, [100, 105, 80, 80])}    # 两格几乎重叠：不唯一，不猜
    assert G.find_cell_by_box(Vol("bid", "01", _loader(dup)), 1, _pack_box([100, 102, 80, 80])) is None


def test_missing_box_falls_back_to_which_cut(monkeypatch):
    cells = {"1:1:1": (100, [100, 100, 80, 80])}
    v = Vol("bid", "01", _loader(cells))
    assert G.check_cell(v, "1:1:1", None)["结论"] == "不符"                          # 没给产物目录：不能问 which_cut
    v.products = "x"
    import guji_manager.cell_at as C
    monkeypatch.setattr(C, "which_cut", lambda *_a: ("备选", ""))
    assert G.check_cell(v, "1:1:1", None)["结论"] == "一致"                          # 夹注半格备选没有同号框
    monkeypatch.setattr(C, "which_cut", lambda *_a: ("核不上", "x"))
    assert G.check_cell(v, "1:1:1", None)["结论"] == "不符"


def test_event_u_must_match_addr_u():
    cells = {"1:1:1": (100, [100, 100, 80, 80])}
    v = Vol("bid", "01", _loader(cells))
    ok = G.check_cell(v, "1:1:1", _pack_box([100, 100, 80, 80]), expect_u=100)
    assert ok["结论"] == "一致"
    bad = G.check_cell(v, "1:1:1", _pack_box([100, 100, 80, 80]), expect_u=555)      # 框对得上，但事件的 u 是别的格（旧号错位）
    assert bad["结论"] == "不符" and "不是同一格" in bad["原因"]
