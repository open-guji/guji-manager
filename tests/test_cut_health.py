"""cut-health／cut-flip（CV2，12-22）：合成包，不依赖 cv。"""
from __future__ import annotations

import json
from pathlib import Path

from guji_manager.ops import cut_health as CH


def _cell(slot, y0, y1, kind="char"):
    return {"slot": slot, "sub": None, "kind": kind, "y0": y0, "y1": y1}


def _col(k, n=10, P=120.0, err=None, shift=0.0):
    cells = [_cell(i + 1, i * P + shift, (i + 1) * P + shift) for i in range(n)] if not err else []
    return {"col": k, "period": P, "cells": cells, "error": err, "flags": []}


def _page(vol: Path, p, cols, P=120.0, step="row_segment"):
    d = vol / step
    d.mkdir(parents=True, exist_ok=True)
    (d / f"p{p:04d}.json").write_text(json.dumps({"cells": {"period": P, "columns": cols}}), encoding="utf-8")


def _vol(tmp, name, pages):
    v = tmp / name
    for p, cols, P in pages:
        _page(v, p, cols, P)
    return v


def test_floor_dpfail_interior_nocols(tmp_path):
    pages = [(i, [_col(k) for k in range(1, 9)], 120.0) for i in range(1, 30)]
    pages.append((30, [_col(1), _col(2), _col(3, err="弹性 DP 无解"), _col(4, err="弹性 DP 无解"), _col(5, err="弹性 DP 无解"), _col(6), _col(7), _col(8)], 70.0))
    pages.append((31, [], None))
    v = _vol(tmp_path, "01", pages)
    sc = CH.scan_vol(v)
    m = sc["metrics"]
    assert m["PAGE_P_FLOOR"] == 1 and sc["detail"]["floor_pages"] == [30]
    assert m["DP_FAIL_COLS"] == 3 and m["DP_FAIL_PAGES3"] == 1
    assert m["INTERIOR_ZERO_COLS"] == 3                      # 0 格列的大列号一侧都有字
    assert m["NOCOLS_UNDECLARED"] == 1
    ev = CH.evaluate(m)
    assert ev["PAGE_P_FLOOR"] == "WARN" and ev["DP_FAIL_PAGES3"] == "WARN"
    # 声明过的页不计
    sc2 = CH.scan_vol(v, declared_pages={30, 31})
    assert sc2["metrics"]["PAGE_P_FLOOR"] == 0 and sc2["metrics"]["NOCOLS_UNDECLARED"] == 0


def test_all_blank_column_is_not_interior_zero(tmp_path):
    blank = {"col": 2, "period": 120.0, "cells": [_cell(i + 1, i * 120, (i + 1) * 120, "blank") for i in range(10)], "error": None, "flags": []}
    v = _vol(tmp_path, "02", [(i, [_col(1), blank, _col(3)], 120.0) for i in range(1, 30)])
    assert CH.scan_vol(v)["metrics"]["INTERIOR_ZERO_COLS"] == 0


def test_uncertain_small_n(tmp_path):
    v = _vol(tmp_path, "03", [(1, [_col(1, err="x")], 70.0)])
    assert set(CH.evaluate(CH.scan_vol(v)["metrics"]).values()) == {"UNCERTAIN"}
    lines = CH.metric_lines("bk", "03", CH.scan_vol(v), "2026-12-22T00:00:00Z")
    assert all(x["quality"] == "UNCERTAIN" and x["tag"].startswith("BOOK.bk.03.CUT.") for x in lines)


def test_flip_thin_cell_shift_caught_at_085_not_075(tmp_path):
    """脉经 1:53:10 型：格整体偏移约 25px、格高正常 → IoU 0.76：0.75 线抓不住、0.85 抓得住。"""
    old = _vol(tmp_path, "old", [(53, [_col(10, n=12, P=155.0)], 155.0)])
    new_cols = _col(10, n=12, P=155.0)
    new_cols["cells"][2] = _cell(3, 310 - 25, 465 - 16)            # 第 3 格上沿 -25、下沿 -16：IoU≈0.76
    new = _vol(tmp_path, "new", [(53, [new_cols], 155.0)])
    assert CH.flip_vol(old, new, iou=0.85)["summary"]["flip_cells"] >= 1
    assert CH.flip_vol(old, new, iou=0.75)["summary"]["flip_cells"] == 0


def test_flip_lost_first_char_and_new_nocols(tmp_path):
    old = _vol(tmp_path, "old", [(7, [_col(1, n=10)], 120.0), (8, [_col(1)], 120.0)])
    newc = _col(1, n=9)                                           # 列首「一」被削：少一格
    new = _vol(tmp_path, "new", [(7, [newc], 120.0), (8, [], None)])
    r = CH.flip_vol(old, new)
    assert r["summary"]["char_lost"] == 1 and r["summary"]["new_nocols_pages"] == 1


def test_zero_cell_page_uses_gate_type(tmp_path):
    v = _vol(tmp_path, "04", [(i, [_col(k) for k in range(1, 9)], 120.0) for i in range(1, 30)])
    _page(v, 30, [_col(k, err="未过交接闸: 页级未过 L1") for k in range(1, 9)], P=0.0)
    _page(v, 31, [_col(k, err="未过交接闸: 页级未过 L1") for k in range(1, 9)], P=0.0)
    for p, t in ((30, "body"), (31, "blank")):
        d = v / "border_detect_gate"
        d.mkdir(exist_ok=True)
        (d / f"p{p:04d}.json").write_text(json.dumps({"border_detect_gate_manifest": {"page_type": t}}), encoding="utf-8")
    sc = CH.scan_vol(v)
    assert sc["detail"]["zero_cell_pages"] == [30]           # 空白页 31 不算
    assert CH.scan_vol(v, declared_pages={30})["metrics"]["ZERO_CELL_PAGES"] == 0
