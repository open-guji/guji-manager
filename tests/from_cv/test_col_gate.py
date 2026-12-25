"""R6 整页／整列丢字检查（GUJI-661）：自造页图与 Step3 产物，不碰真书。"""
from __future__ import annotations

import cv2
import numpy as np

from guji_manager.ops.col_gate import check_page

W, H, PERIOD, CW = 1000, 900, 100, 160
XS = [200, 400, 600]                    # 三列的图上左缘


def _glyph(img, x, y, w=110, h=90):
    """画一个「字」：框＋十字笔画，填充率与连通性像真字。"""
    cv2.rectangle(img, (x, y), (x + w, y + h), 0, 12)
    cv2.line(img, (x + w // 2, y), (x + w // 2, y + h), 0, 12)
    cv2.line(img, (x, y + h // 2), (x + w, y + h // 2), 0, 12)


def _page(skip=None):
    img = np.full((H, W), 255, np.uint8)
    for ci, x0 in enumerate(XS):
        for s in range(6):
            if skip != (ci, s):
                _glyph(img, x0 + 25, 100 + s * PERIOD + 5)
    return img


def _step3(cols=(0, 1, 2), blank=()):
    """`quad_page` 横向镜像：x_page = W − x_img。"""
    out = []
    for ci in cols:
        x0, x1 = XS[ci], XS[ci] + CW
        cells = []
        for s in range(6):
            y0, y1 = 100 + s * PERIOD, 100 + (s + 1) * PERIOD
            cells.append({"kind": "blank" if (ci, s) in blank else "char", "slot": s + 1,
                          "quad_page": [[W - x1, y0], [W - x0, y0], [W - x0, y1], [W - x1, y1]]})
        out.append({"col": ci + 1, "cells": cells})
    return {"columns": out, "period": PERIOD}


def _kinds(fs):
    return sorted((f.kind, f.col) for f in fs)


def test_clean_page_reports_nothing():
    assert check_page(_page(), 1, _step3()) == []


def test_blank_cell_over_ink_is_dropped():
    fs = check_page(_page(), 1, _step3(blank={(1, 2)}))
    assert _kinds(fs) == [("dropped", 2)]


def test_cell_over_empty_paper_is_fine():
    assert check_page(_page(skip=(1, 2)), 1, _step3(blank={(1, 2)})) == []


def test_missing_column_found():
    fs = check_page(_page(), 1, _step3(cols=(0, 2)))
    assert [f.kind for f in fs] == ["col_missing"]
    assert 400 <= fs[0].detail["x0"] <= 460


def test_stain_and_frame_bar_are_not_characters():
    img = _page(skip=(1, 2))
    rng = np.random.default_rng(0)
    patch = img[400:490, 425:515]
    patch[rng.random(patch.shape) < 0.12] = 0                                            # 污渍碎点
    cv2.rectangle(img, (425, 410), (535, 450), 0, -1)                                    # 版框折角的粗黑块
    assert check_page(img, 1, _step3(blank={(1, 2)})) == []


def test_frame_bar_inside_column_band_is_not_dropped():
    """列框纵向范围伸进版框下黑条（刷淡、毛边）时，黑条残边不算丢字；同页真有字没接住的仍报。"""
    rng = np.random.default_rng(1)
    bar = np.full((70, 700), 255, np.uint8)
    bar[rng.random(bar.shape) < 0.88] = 0                                                # 刷淡：粗点密布
    bar[:6] = 0
    img = _page()
    img[705:775, 150:850] = bar
    assert check_page(img, 1, _step3()) == []
    assert ("dropped", 2) in _kinds(check_page(img, 1, _step3(blank={(1, 3)})))


def _mk(page, x0, x1, n_cols=13, col_w=240):
    return {"kind": "col_missing", "page": page, "col": None, "x0": x0, "x1": x1, "page_w": 4000, "col_w": col_w, "n_cols": n_cols}


def test_stable_edge_band_is_dropped_but_lone_missing_column_stays():
    """整册里反复出现在同一位置、窄于列宽、且该页列数齐全的窄条是书口／框外墨，排除；个别页的整列没切出照报。"""
    from guji_manager.ops.col_gate import drop_stable_edge_bands
    band = [_mk(p, 420 + (p % 3) * 20, 600 + (p % 3) * 20) for p in range(1, 21)]      # 20 页左侧同一位置，条宽 180 < 列宽
    lone = _mk(7, 1800, 1980)                                                         # 只在 p7 的中间
    dropped_char = {"kind": "dropped", "page": 3, "col": 2, "n": 1, "runs": [[1, 2]]}
    keep, gone = drop_stable_edge_bands(band + [lone, dropped_char], 100, 13)
    assert lone in keep and dropped_char in keep and len(gone) == 20
    keep2, gone2 = drop_stable_edge_bands(band[:5] + [lone], 100, 13)                  # 簇太小（<6 页）不排除
    assert gone2 == [] and len(keep2) == 6


def test_same_column_missing_on_every_page_is_never_called_a_band():
    """每页同一位置都漏同一列：该页列数比版式少一列（或条宽≈整列宽），必须全报，不能当书口排除。"""
    from guji_manager.ops.col_gate import drop_stable_edge_bands
    miss = [_mk(p, 420, 600, n_cols=12) for p in range(1, 21)]                         # 20 页都少一列（13 列版）
    keep, gone = drop_stable_edge_bands(miss, 100, 13)
    assert gone == [] and len(keep) == 20
    keep, gone = drop_stable_edge_bands([_mk(p, 420, 600) for p in range(1, 21)], 100)  # 册没写版式列数：一概不排除
    assert gone == [] and len(keep) == 20
    wide = [_mk(p, 420, 650, n_cols=13) for p in range(1, 21)]                         # 条宽 230≈整列宽 240：照报
    keep, gone = drop_stable_edge_bands(wide, 100, 13)
    assert gone == [] and len(keep) == 20


def test_band_summary_names_pages_and_position():
    from guji_manager.ops.col_gate import band_summary, drop_stable_edge_bands
    band = [_mk(p, 420, 600) for p in range(1, 11)]
    _, gone = drop_stable_edge_bands(band, 100, 13)
    line = band_summary(gone)[0]
    assert "左" in line and "x≈420–600" in line and "10 页" in line and "[1, 2" in line
