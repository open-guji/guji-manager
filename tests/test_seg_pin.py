"""guji seg pin 的纯编辑函数（seg_pin.apply_edit／slot_map／make_item）。"""
from __future__ import annotations

import pytest

from guji_manager import seg_pin as sp

CX = (2.0, 98.0)


def _col(*spans):
    return [{"slot": i, "sub": None, "kind": "char", "x0": 2.0, "x1": 98.0, "y0": float(a), "y1": float(b)}
            for i, (a, b) in enumerate(spans, 1)]


def _ys(cells):
    return [(c["slot"], c["y0"], c["y1"]) for c in cells]


def test_split_renumbers():
    out = sp.apply_edit(_col((0, 100), (100, 220), (220, 300)), ("split", "2@160"), CX)
    assert _ys(out) == [(1, 0, 100), (2, 100, 160), (3, 160, 220), (4, 220, 300)]


def test_merge_union():
    out = sp.apply_edit(_col((0, 100), (100, 150), (150, 220), (220, 300)), ("merge", "2-3"), CX)
    assert _ys(out) == [(1, 0, 100), (2, 100, 220), (3, 220, 300)]


def test_insert_after_and_front_and_delete():
    c = _col((50, 100), (100, 200))
    assert _ys(sp.apply_edit(c, ("insert-after", "1@100:150"), CX))[1] == (2, 100, 150)
    assert _ys(sp.apply_edit(c, ("insert-after", "0@0:50"), CX))[0] == (1, 0, 50)
    assert _ys(sp.apply_edit(c, ("delete", "1"), CX)) == [(1, 100, 200)]


def test_move_and_ys():
    out = sp.apply_edit(_col((0, 100), (100, 200)), ("move", "1.y1=95"), CX)
    assert out[0]["y1"] == 95.0
    out = sp.apply_edit([], ("ys", "10,100,190"), CX)
    assert _ys(out) == [(1, 10, 100), (2, 100, 190)] and out[0]["x0"] == 2.0 and out[0]["x1"] == 98.0


def test_jiazhu_kept_together_and_split_refused():
    cells = _col((0, 100)) + [
        {"slot": 2, "sub": "a", "kind": "jiazhu_a", "x0": 50.0, "x1": 98.0, "y0": 100.0, "y1": 150.0},
        {"slot": 2, "sub": "b", "kind": "jiazhu_b", "x0": 2.0, "x1": 50.0, "y0": 100.0, "y1": 150.0}]
    out = sp.apply_edit(cells, ("delete", "1"), CX)
    assert [(c["slot"], c["sub"]) for c in out] == [(1, "a"), (1, "b")]
    with pytest.raises(sp.PinError):
        sp.apply_edit(cells, ("split", "2@120"), CX)
    with pytest.raises(sp.PinError):
        sp.apply_edit(cells, ("merge", "1-2"), CX)


def test_bad_inputs():
    c = _col((0, 100))
    for e in (("split", "1@150"), ("split", "9@50"), ("ys", "10,5"), ("move", "1.z=3"), ("move", "1.y1=-5")):
        with pytest.raises(sp.PinError):
            sp.apply_edit(c, e, CX)


def test_slot_map():
    before = _col((0, 100), (100, 220), (220, 300))
    after = sp.apply_edit(before, ("split", "2@160"), CX)
    rows = sp.slot_map(before, after)
    assert (1, 1, "同") in rows and (3, 4, "改号") in rows and (2, 2, "改框") in rows and any(r[2] == "新增" for r in rows)


def test_make_item_keeps_history():
    d = sp.Draft("vol01", 88, 4, _col((0, 100)), CX, "row_segment")
    it = sp.make_item(d, "拆閣領")
    assert it["id"] == "vol01:88:4" and it["history"][0]["change"] == "created" and it["status"] == "active"
    it2 = sp.make_item(d, "再改", prev=it)
    assert [h["change"] for h in it2["history"]] == ["created", "updated"]


def test_write_item_replaces_same_id(tmp_path):
    p = tmp_path / "items.jsonl"
    d = sp.Draft("vol01", 88, 4, _col((0, 100)), CX, "row_segment")
    other = dict(sp.make_item(sp.Draft("vol01", 88, 5, _col((0, 50)), CX, "row_segment"), "x"))
    sp.write_item(p, other)
    sp.write_item(p, sp.make_item(d, "一"))
    sp.write_item(p, sp.make_item(d, "二"))
    rows = sp.read_items(p)
    assert [r["id"] for r in rows] == ["vol01:88:5", "vol01:88:4"]
    assert rows[1]["history"][-1]["why"] == "二"


def _jz(slot, y0, y1, ax=(50.0, 98.0), bx=(2.0, 50.0)):
    return [{"slot": slot, "sub": "a", "kind": "jiazhu_a", "x0": ax[0], "x1": ax[1], "y0": float(y0), "y1": float(y1)},
            {"slot": slot, "sub": "b", "kind": "jiazhu_b", "x0": bx[0], "x1": bx[1], "y0": float(y0), "y1": float(y1)}]


def test_move_one_side_of_jiazhu():
    """ZM 12-03 殿本 35:165:8：夹注右行被列窗截半，只放宽 a 的右沿，b 不动。"""
    cells = _col((0, 100)) + _jz(2, 100, 150) + _jz(3, 150, 200) + _jz(4, 200, 250)
    out = sp.apply_edit(cells, ("move", "2-3a.x1=110"), CX)
    got = {(c["slot"], c["sub"]): c["x1"] for c in out}
    assert got[(2, "a")] == got[(3, "a")] == 110.0 and got[(4, "a")] == 98.0
    assert got[(2, "b")] == got[(3, "b")] == 50.0 and got[(1, None)] == 98.0
    out = sp.apply_edit(cells, ("move", "3b.x0=0"), CX)
    assert [c["x0"] for c in out if c["slot"] == 3] == [50.0, 0.0]
    # 范围不带半边＝整组；范围里夹着正文格，带半边时正文格跳过
    out = sp.apply_edit(cells, ("move", "1-4a.y0=1"), CX)
    assert next(c for c in out if c["slot"] == 1)["y0"] == 0.0
    with pytest.raises(sp.PinError):
        sp.apply_edit(cells, ("move", "1a.x1=99"), CX)     # 正文格没有 a 半
    for bad in ("2c.x1=1", "4-2a.x1=1", "2a.x1=abc", "9a.x1=1"):
        with pytest.raises(sp.PinError):
            sp.apply_edit(cells, ("move", bad), CX)


def test_parse_slot_ref():
    assert sp.parse_slot_ref("7") == (7, 7, None)
    assert sp.parse_slot_ref("7a") == (7, 7, "a")
    assert sp.parse_slot_ref("7-11b") == (7, 11, "b")


def test_lint_cells_ok_and_problems():
    ok = _col((0, 100)) + _jz(2, 100, 150)
    assert sp.lint_cells(ok) == ([], [])
    # a 在左 → 错
    bad = _col((0, 100)) + _jz(2, 100, 150, ax=(2.0, 50.0), bx=(50.0, 98.0))
    assert any("a 在 b 左边" in p for p in sp.lint_cells(bad)[0])
    # 中心库现有钉子的写法都不报：只有一半的夹注、格号跳号、kind=char 带 sub、略为负的 y
    loose = _col((-4, 100)) + _jz(2, 100, 150)[:1]
    loose[1]["kind"] = "char"
    loose += [dict(c, slot=5) for c in _col((150, 200))]
    assert sp.lint_cells(loose) == ([], [])
    # 格号排反 → 错；不是数 → 错
    rev = _col((0, 100), (100, 200))
    rev[0]["slot"], rev[1]["slot"] = 2, 1
    assert any("格号要自上而下" in p for p in sp.lint_cells(rev)[0])
    assert any("不是数" in p for p in sp.lint_cells(_col((0, float("nan"))))[0])
    # 框叠上只提示；y 交 x 不交（职名页左右错开）不提示
    errs, hints = sp.lint_cells(_col((0, 120), (100, 200)))
    assert errs == [] and any("叠上" in h for h in hints)
    side = _col((0, 120)) + [{"slot": 2, "sub": None, "kind": "char", "x0": 120.0, "x1": 160.0, "y0": 100.0, "y1": 200.0}]
    assert sp.lint_cells(side) == ([], [])
    # 只放宽 a 的右沿（手改常见）不报
    assert sp.lint_cells(_col((0, 100)) + _jz(2, 100, 150, ax=(50.0, 112.0))) == ([], [])


def test_lint_item_hints():
    d = sp.Draft("vol01", 88, 4, _col((0, 100)), CX, "row_segment")
    it = sp.make_item(d, "x")
    it["input"] = {}
    errs, hints = sp.lint_item(it)
    assert errs == [] and any("column_basis" in h for h in hints)
    it["expected"]["cells"] = []
    assert sp.lint_item(it)[0]


def test_pins_lint_cli(tmp_path, capsys):
    import argparse

    from guji_manager import cli_seg
    p = tmp_path / "items.jsonl"
    good = sp.make_item(sp.Draft("vol01", 88, 4, _col((0, 100)) + _jz(2, 100, 150), CX, "row_segment"), "x")
    bad = sp.make_item(sp.Draft("vol01", 88, 5, _col((0, 100)) + _jz(2, 100, 150, ax=(2.0, 50.0), bx=(50.0, 98.0)),
                                CX, "row_segment"), "x")
    sp.write_item(p, good)
    sp.write_item(p, bad)
    ns = argparse.Namespace(seg_cmd="pins-lint", targets=["vol01:88:4"], workspace=None, items=str(p))
    with pytest.raises(SystemExit) as e:
        cli_seg.cmd_seg(ns)
    assert e.value.code == 0
    ns.targets = ["vol01"]
    with pytest.raises(SystemExit) as e:
        cli_seg.cmd_seg(ns)
    assert e.value.code == 3 and "a 在 b 左边" in capsys.readouterr().out


def test_lint_item_bad_slot():
    it = {"expected": {"cells": [{"slot": "x", "x0": 0, "x1": 1, "y0": 0, "y1": 1}]}}
    assert sp.lint_item(it)[0]


def test_kind_edit():
    """CV0 12-04：seg pin --kind 改格种类，不再手改分片。"""
    cells = _col((0, 100), (100, 200), (200, 300)) + _jz(4, 300, 350)
    out = sp.apply_edit(cells, ("kind", "2=blank"), CX)
    assert [c["kind"] for c in out] == ["char", "blank", "char", "jiazhu_a", "jiazhu_b"]
    assert [c["kind"] for c in sp.apply_edit(out, ("kind", "2=char"), CX)][1] == "char"
    out = sp.apply_edit(cells, ("kind", "1-3=blank"), CX)
    assert [c["kind"] for c in out][:3] == ["blank"] * 3
    out = sp.apply_edit(cells, ("kind", "4a=blank"), CX)
    assert [(c["sub"], c["kind"]) for c in out if c["slot"] == 4] == [("a", "blank"), ("b", "jiazhu_b")]
    back = sp.apply_edit(out, ("kind", "4a=jiazhu"), CX)
    assert [c["kind"] for c in back if c["slot"] == 4] == ["jiazhu_a", "jiazhu_b"]
    out = sp.apply_edit(cells, ("kind", "4=blank"), CX)
    assert [c["kind"] for c in out if c["slot"] == 4] == ["blank", "blank"]
    assert out[3]["sub"] == "a"                                  # 半边照留
    for bad in ("2=jiazhu", "4a=char", "1a=blank", "2=foo", "2", "9=blank"):
        with pytest.raises(sp.PinError):
            sp.apply_edit(cells, ("kind", bad), CX)


class _C:
    def __init__(self, slot, sub, kind, x0, x1, y0, y1):
        self.slot, self.sub, self.kind, self.x0, self.x1, self.y0, self.y1 = slot, sub, kind, x0, x1, y0, y1


class _Col:
    def __init__(self, col, cells):
        self.col, self.cells, self.content_x = col, cells, (2.0, 200.0)

    def model_dump(self):
        return {"col": self.col, "cells": [vars(c) for c in self.cells]}


class _Page:
    def __init__(self, cols):
        self.columns = cols


def test_draft_uses_alt_cut(monkeypatch, tmp_path):
    """MJ 12-04 脉经 1:18:12：收尾改用备选切法的列，起稿要取备选那份（夹注 1a/1b），不是主切法的并格。"""
    main = _Page([_Col(12, [_C(1, None, "char", 86, 284, 717, 863)])])
    alt = _Page([_Col(12, [_C(1, "a", "jiazhu_a", 186, 284, 722, 849), _C(1, "b", "jiazhu_b", 91, 191, 730, 859)])])

    class Store:
        def read(self, *a):
            return main
    monkeypatch.setattr("guji_manager._cv.read_view", lambda st, *a: alt)
    monkeypatch.setattr(sp, "items_path", lambda: tmp_path / "items.jsonl")
    d, prev = sp.draft_from_data("1", 18, 12, store=Store())
    assert prev is None and "备选" in d.source
    assert [(c["slot"], c["sub"], c["kind"]) for c in d.cells] == [(1, "a", "jiazhu_a"), (1, "b", "jiazhu_b")]
    monkeypatch.setattr("guji_manager._cv.read_view", lambda st, *a: main)
    d, _ = sp.draft_from_data("1", 18, 12, store=Store())
    assert d.source == "row_segment" and [c["kind"] for c in d.cells] == ["char"]
