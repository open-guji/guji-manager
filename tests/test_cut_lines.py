"""切缝折线导出（12-29 审阅卡调整切分）：cv seam → 左上原点页折线、简化、cord cells[].cut 透传、换帧跟着搬。"""
from types import SimpleNamespace as NS

from guji_manager.formats import cut_lines as cl
from guji_manager.formats import guji_char_cord as cc
from guji_manager.formats.guji_page import remap_geometry


class _Shift:
    """假映射：列图 (x, y) → 右上原点 (x_tr, y)＝(列右界 100 处起往左，y＋10)。"""
    def to_page_tr(self, x, y):
        return (100.0 + x, y + 10.0)


W = 400


def test_rdp_keeps_corner_and_ends():
    pts = [(float(x), 0.0 if x <= 10 else float(x - 10)) for x in range(21)]
    out = cl.rdp(pts, 0.5)
    assert out[0] == pts[0] and out[-1] == pts[-1]
    assert (10.0, 0.0) in out and len(out) == 3


def test_simplify_caps_points():
    zig = [(float(x), float(x % 2) * 5) for x in range(200)]
    assert len(cl.simplify(zig, 24)) <= 24


def test_cell_cut_straight_cell_is_none():
    c = NS(x0=0.0, x1=30.0, y0=5.0, y1=40.0, seam_top=None, seam_bottom=None)
    assert cl.cell_cut(c, _Shift(), W) is None


def test_cell_cut_maps_seam_to_top_left():
    # 上缝在列图 x=0..30：前半 y=5，后半 y=9（台阶）
    seam = [5] * 15 + [9] * 16
    c = NS(x0=0.0, x1=30.0, y0=5.0, y1=40.0, seam_top=seam, seam_bottom=None)
    cut = cl.cell_cut(c, _Shift(), W)
    assert cut is not None
    t, b = cut["t"], cut["b"]
    # x_tl = (W-1) - (100 + x)：列图 x=0 → 299，x=30 → 269；从左到右排
    assert t[0][0] == 269.0 and t[-1][0] == 299.0
    assert all(q[0] > p[0] for p, q in zip(t, t[1:]))
    # 左端（列图右侧 x 大）是 y=9+10，右端是 5+10
    assert t[0][1] == 19.0 and t[-1][1] == 15.0
    assert 3 <= len(t) <= 24
    # 下边是直线：两端点，y = y1 + 10
    assert b == [[269.0, 50.0], [299.0, 50.0]]


def test_cell_cut_clips_seam_to_cell_width():
    # 夹注半格：缝比格宽（从 x0 起 60 个点），只取格内 [x0, x1]
    c = NS(x0=10.0, x1=20.0, y0=0.0, y1=30.0, seam_top=None, seam_bottom=[30] * 60)
    cut = cl.cell_cut(c, _Shift(), W)
    xs = [p[0] for p in cut["b"]]
    assert min(xs) >= (W - 1) - (100 + 20.5) and max(xs) <= (W - 1) - (100 + 9.5)


def test_cell_cut_without_mapper_is_none():
    c = NS(x0=0.0, x1=30.0, y0=5.0, y1=40.0, seam_top=[5] * 31, seam_bottom=None)
    assert cl.cell_cut(c, None, W) is None


def _pj(cut=None):
    cell = {"a": "3:1:1", "o": 0, "c": "甲", "box": [0, 0, 10, 10]}
    if cut:
        cell["cut"] = cut
    return {"book": {"id": "b"}, "volume": 1, "n_chars": 1,
            "pages": [{"page": 3, "canvas": {"id": "c3", "width": 100, "height": 100}, "image": {"width": 100, "height": 100},
                       "columns": [{"n": 1, "runs": [{"o": [0, 1], "lane": "main"}]}], "cells": [cell]}]}


def _cord_cell(files):
    cord = next(v for k, v in files.items() if k.endswith(".cord.json"))
    return cord["pages"][0]["cells"][0]


def test_cord_passes_cut_through():
    cut = {"t": [[0.0, 1.0], [5.0, 2.5], [10.0, 1.0]], "b": [[0.0, 10.0], [10.0, 10.0]]}
    files, _ = cc.from_pages_json(_pj(cut), chapter="001")
    assert _cord_cell(files)["cut"] == cut
    files, _ = cc.from_pages_json(_pj(), chapter="001")
    assert "cut" not in _cord_cell(files)


def test_remap_geometry_moves_cut_and_drops_broken():
    page = {"glyphs": [{"box": [10, 10, 20, 20], "cut": {"t": [[10, 10], [20, 12], [30, 10]], "b": [[10, 30], [30, 30]]}}]}
    src = {"width": 100, "height": 100, "region": [0, 0, 100, 100]}
    dst = {"width": 200, "height": 200, "region": [0, 0, 100, 100]}    # 同一块源图、放大一倍
    remap_geometry(page, src, dst)
    assert page["glyphs"][0]["cut"]["t"] == [[20.0, 20.0], [40.0, 24.0], [60.0, 20.0]]
    page = {"glyphs": [{"box": [10, 10, 20, 20], "cut": {"t": [[10, 10]], "b": [[10, 30], [30, 30]]}}]}
    remap_geometry(page, src, dst)
    assert "cut" not in page["glyphs"][0]


def test_real_mapper_matches_quad_page():
    """真 cv ColumnMapper：直边两端点＝cv quad_page 角点换左上原点（与字框 box 同一套坐标）。"""
    from guji_manager._cv import ColumnMapper
    from open_guji_cv.seg.frame_types import VLine
    left, right = VLine(x_at_top=300.0, slope=0.01), VLine(x_at_top=460.0, slope=0.004)
    m = ColumnMapper(900, left, right, 100.0, 1000.0)
    c = NS(x0=20.0, x1=120.0, y0=200.0, y1=300.0, seam_top=[200 + (i % 7) for i in range(101)], seam_bottom=None)
    cut = cl.cell_cut(c, m, 900)
    q = m.quad_tr(c.x0, c.y0, c.x1, c.y1)          # 右上、左上、左下、右下（按输入角序）
    want_b = sorted([[round(899 - q[3][0], 1), round(q[3][1], 1)], [round(899 - q[2][0], 1), round(q[2][1], 1)]])
    assert cut["b"] == want_b
    assert len(cut["t"]) <= 24 and all(b[0] > a[0] for a, b in zip(cut["t"], cut["t"][1:]))
