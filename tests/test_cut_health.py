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
    assert m["DP_NOSOL_COLS"] == 3 and m["DP_NOSOL_PAGES3"] == 1
    assert m["ZERO_CELL_COLS"] == 3                      # 0 格列的大列号一侧都有字
    assert m["NOCOLS_UNDECLARED"] == 1
    ev = CH.evaluate(m)
    assert ev["PAGE_P_FLOOR"] == "WARN" and ev["DP_NOSOL_PAGES3"] == "WARN"
    # 声明过的页不计
    sc2 = CH.scan_vol(v, declared_pages={30, 31})
    assert sc2["metrics"]["PAGE_P_FLOOR"] == 0 and sc2["metrics"]["NOCOLS_UNDECLARED"] == 0


def test_all_blank_column_is_not_interior_zero(tmp_path):
    blank = {"col": 2, "period": 120.0, "cells": [_cell(i + 1, i * 120, (i + 1) * 120, "blank") for i in range(10)], "error": None, "flags": []}
    v = _vol(tmp_path, "02", [(i, [_col(1), blank, _col(3)], 120.0) for i in range(1, 30)])
    assert CH.scan_vol(v)["metrics"]["ZERO_CELL_COLS"] == 0


def test_uncertain_small_n(tmp_path):
    v = _vol(tmp_path, "03", [(1, [_col(1, err="x")], 70.0)])
    ev = CH.evaluate(CH.scan_vol(v)["metrics"])
    assert ev.pop("ZERO_CELL_PAGES") == "MISSING" and set(ev.values()) == {"UNCERTAIN"}      # 没有闸文件 → 缺失
    lines = CH.metric_lines("bk", "03", CH.scan_vol(v), "2026-12-22T00:00:00Z")
    assert all(x["quality"] in ("UNCERTAIN", "MISSING") and x["tag"].startswith("BOOK.bk.03.CUT.") for x in lines)
    assert all(x["value"] is None for x in lines if x["quality"] == "MISSING")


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


def test_missing_is_not_zero(tmp_path):
    """没取到包／缺闸文件：指标是 MISSING（value null），不能写成 0（CV1 采集脚本的同款 bug）。"""
    empty = tmp_path / "05"
    empty.mkdir()
    sc = CH.scan_vol(empty)
    assert sc["missing"] == ["row_segment"] and all(v is None for k, v in sc["metrics"].items() if k not in ("N_PAGES", "N_COLS"))
    assert set(CH.evaluate(sc["metrics"]).values()) == {"MISSING"}
    lines = CH.metric_lines("bk", "05", sc, "2026-12-22T00:00:00Z")
    assert lines and all(x["value"] is None and x["quality"] == "MISSING" for x in lines)
    # 有 row_segment、没有闸文件：只有 ZERO_CELL_PAGES 缺失，其余照算
    v = _vol(tmp_path, "06", [(i, [_col(k) for k in range(1, 9)], 120.0) for i in range(1, 30)])
    sc2 = CH.scan_vol(v)
    assert sc2["metrics"]["ZERO_CELL_PAGES"] is None and sc2["missing"] == ["border_detect_gate"]
    assert sc2["metrics"]["PAGE_P_FLOOR"] == 0
    assert CH.evaluate(sc2["metrics"])["ZERO_CELL_PAGES"] == "MISSING"
    assert CH.missing_line("bk", "05", "t", "x")["quality"] == "MISSING"


def test_flip_new_tall_and_short_cells_even_if_column_already_has_tall(tmp_path):
    """脉经 1:53:10：该列本来就有一个 1.38P 的高格，格 2 又被吃成 1.64P、格 3 变 0.43P——列级「有无高格」看不出，逐格要抓到。"""
    oldc = _col(10, n=12, P=155.0)
    oldc["cells"][6] = _cell(7, 1000, 1000 + 214)                  # 已有的高格 1.38P
    newc = _col(10, n=12, P=155.0)
    newc["cells"][6] = _cell(7, 1000, 1000 + 214)
    newc["cells"][1] = _cell(2, 155, 155 + 254)                   # 格 2：1.0P → 1.64P
    newc["cells"][2] = _cell(3, 155 + 254, 155 + 254 + 66)        # 格 3：1.0P → 0.43P
    old = _vol(tmp_path, "o", [(53, [oldc], 155.0)])
    new = _vol(tmp_path, "n", [(53, [newc], 155.0)])
    r = CH.flip_vol(old, new)
    tags = r["rows"][0]["tags"]
    assert any(t.startswith("NEW_TALL") for t in tags) and any(t.startswith("NEW_SHORT") for t in tags)


def test_flip_tiers_and_tvq_lines(tmp_path):
    oldc, newc = _col(10, n=12, P=155.0), _col(10, n=12, P=155.0)
    newc["cells"][1] = _cell(2, 155, 155 + 254)
    newc["cells"][2] = _cell(3, 155 + 254, 155 + 254 + 66)
    old = _vol(tmp_path, "o", [(53, [oldc], 155.0)])
    new = _vol(tmp_path, "n", [(53, [newc], 155.0)])
    r = CH.flip_vol(old, new)
    assert r["rows"][0]["tier"] == "A" and r["summary"]["tier_a_cols"] == 1
    ls = CH.flip_metric_lines("b", "01", r["summary"], "2026-12-22T00:00:00Z", "v1", "v2")
    d = {x["tag"].rsplit(".", 1)[1]: x for x in ls}
    assert d["FLIP_A_COLS"]["value"] == 1 and d["FLIP_A_COLS"]["quality"] == "UNCERTAIN" and d["FLIP_A_COLS"]["window"] == "flip:v1..v2"


def test_flip_head_in_catches_clipped_first_cell(tmp_path):
    """后汉书 01 p168 c7：列首「一」被削＝首格 y0 由 0 变 40（P≈120，0.33P）；格数、格高都不触发 A 档旧判据。"""
    oldc, newc = _col(7, n=12, P=120.0), _col(7, n=12, P=120.0)
    newc["cells"][0] = _cell(1, 40, 120)
    old = _vol(tmp_path, "o", [(168, [oldc], 120.0)])
    new = _vol(tmp_path, "n", [(168, [newc], 120.0)])
    r = CH.flip_vol(old, new)
    assert "HEAD_IN" in r["rows"][0]["tags"] and r["rows"][0]["tier"] == "A"


def test_merge_suspects(tmp_path):
    def col_with(k, n, tall_at=None, r=2.0):
        cells, y = [], 0.0
        for i in range(n):
            h = 100.0 * (r if i == tall_at else 1.0)
            cells.append(_cell(i + 1, y, y + h))
            y += h
        return {"col": k, "period": 100.0, "cells": cells, "error": None, "flags": []}
    cols = [col_with(1, 20, tall_at=5), col_with(2, 20, tall_at=7, r=1.5), col_with(3, 12, tall_at=3), col_with(4, 20)]
    v = _vol(tmp_path, "01", [(1, cols, 100.0)])
    sc = CH.scan_vol(v)
    ms = sc["detail"]["merge_suspects"]
    assert [(x["col"], x["slot"], x["tier"]) for x in ms] == [(1, 6, "STRONG"), (2, 8, "WEAK")]   # 12 格短列不看
    assert sc["metrics"]["MERGE_SUSPECT_STRONG"] == 1 and sc["metrics"]["MERGE_SUSPECT_CELLS"] == 2
    ls = {x["tag"].split(".")[-1]: x for x in CH.metric_lines("B", "01", sc, "2026-12-22T00:00:00Z")}
    assert ls["MERGE_SUSPECT_STRONG"]["detail"]["cells"] == ["1:1:6@2.0"] and ls["MERGE_SUSPECT_STRONG"]["detail"]["status"] == "UNCERTAIN"
    miss = CH.scan_vol(tmp_path / "nope")
    assert miss["metrics"]["MERGE_SUSPECT_STRONG"] is None


def test_layout_cuts_stale(tmp_path):
    def col(k, n, flag):
        c = _col(k, n)
        c["flags"] = [flag] if flag else []
        return c
    old = _vol(tmp_path, "old", [(1, [col(1, 23, "layout_cuts：格线按表"), col(2, 23, "layout_cuts：格线按表"), col(3, 20, None)], 120.0)])
    new = _vol(tmp_path, "new", [(1, [col(1, 22, "layout_cuts_stale：表的格线与列图高或格号对不上，没套"), col(2, 23, "layout_cuts：格线按表"), col(3, 20, None)], 120.0)])
    m = CH.scan_vol(new)["metrics"]
    assert (m["LAYOUT_CUTS_STALE_COLS"], m["LAYOUT_CUTS_STALE_PAGES"], m["LAYOUT_CUTS_APPLIED_COLS"]) == (1, 1, 1)
    assert CH.scan_vol(old)["metrics"]["LAYOUT_CUTS_STALE_COLS"] == 0
    f = CH.flip_vol(old, new)
    assert f["summary"]["layout_stale_cols"] == 1 and f["summary"]["layout_stale_short_cols"] == 1
    assert f["rows"][0]["tier"] == "A" and "LAYOUT_STALE 23->22" in f["rows"][0]["tags"]
