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


def test_ys_half_relayout_one_side():
    """汉书 02 p180:8：夹注 a 半并格＋列尾劈开，整体错位；只重排 a 半 y，b 半、x、格号不动。"""
    cells = _col((0, 100)) + _jz(2, 100, 150) + _jz(3, 150, 200) + _jz(4, 200, 250)
    out = sp.apply_edit(cells, ("ys-half", "2-4a=100,120,190,250"), CX)
    a = {c["slot"]: (c["y0"], c["y1"]) for c in out if c["sub"] == "a"}
    b = {c["slot"]: (c["y0"], c["y1"]) for c in out if c["sub"] == "b"}
    assert a == {2: (100.0, 120.0), 3: (120.0, 190.0), 4: (190.0, 250.0)}
    assert b == {2: (100.0, 150.0), 3: (150.0, 200.0), 4: (200.0, 250.0)}
    assert [c["slot"] for c in out] == [1, 2, 2, 3, 3, 4, 4]
    assert all(c["x0"] == (50.0 if c["sub"] == "a" else c["x0"]) for c in out if c["sub"] == "a")
    assert sp.lint_cells(out)[0] == []
    for bad in ("2-4a=100,120,190",          # 线数不对
                "2-4a=100,190,120,250",      # 不单调
                "2-4=100,120,190,250",       # 没写半边
                "1-2a=0,50,100",             # 第 1 格是正文格
                "2-4a=1,x,3,4", "2-4a"):
        with pytest.raises(sp.PinError):
            sp.apply_edit(cells, ("ys-half", bad), CX)


def test_whole_merges_ab_pairs_back_to_char():
    """汉书 23 p5–7：正文大字被表按夹注拆成 a/b 半格，--whole 并回整格，格数、格号不变。"""
    cells = _col((0, 100)) + _jz(2, 100, 150) + _jz(3, 152, 200)
    out = sp.apply_edit(cells, ("whole", "2-3"), CX)
    assert [c["slot"] for c in out] == [1, 2, 3]
    assert all(c["kind"] == "char" and c["sub"] is None for c in out)
    assert (out[1]["y0"], out[1]["y1"]) == (100.0, 150.0) and (out[2]["y0"], out[2]["y1"]) == (152.0, 200.0)
    assert out[1]["x0"] == min(c["x0"] for c in cells if c["slot"] == 2) and out[1]["x1"] == max(c["x1"] for c in cells if c["slot"] == 2)
    assert sp.lint_cells(out)[0] == []
    for bad in ("1", "2a", "2-9", "3-2"):      # 已是正文格、带半边、没有该格、范围反
        with pytest.raises(sp.PinError):
            sp.apply_edit(cells, ("whole", bad), CX)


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
    for bad in ("4a=char", "1a=blank", "2=foo", "2", "9=blank", "4a=solo", "4=solo"):
        with pytest.raises(sp.PinError):
            sp.apply_edit(cells, ("kind", bad), CX)


def test_kind_edit_solo():
    """MJ 12-04：單行小注 --kind N=solo（jiazhu_solo，sub 空），改回 --kind N=char；以前只能借 jiazhu_a 的壳。"""
    cells = _col((0, 100), (100, 200), (200, 300))
    out = sp.apply_edit(cells, ("kind", "2=solo"), CX)
    assert [(c["sub"], c["kind"]) for c in out] == [(None, "char"), (None, "jiazhu_solo"), (None, "char")]
    assert [c["kind"] for c in sp.apply_edit(out, ("kind", "2=char"), CX)][1] == "char"
    assert not sp.lint_item({"expected": {"cells": out}})[0]


def _cc(col, spans, alt_id=None):
    from types import SimpleNamespace as N
    cells = [N(slot=i, sub=None, kind="char", x0=2.0, x1=98.0, y0=float(a), y1=float(b)) for i, (a, b) in enumerate(spans, 1)]
    return N(col=col, cells=cells, content_x=(2.0, 98.0), alt_id=alt_id)


class _Store:
    def __init__(self, root, pc):
        self.root, self.pc = root, pc

    def read(self, book, step, key, kind):
        return self.pc

    def path(self, book, step, key):
        return self.root / step / f"{key}.json"


def test_draft_from_alt_when_decide_picked_alt(tmp_path, monkeypatch):
    """收尾挑了备选切法的列：从备选那份起稿（脉经 1:18:12，主切法起稿把 1a/1b 并成整字读「輕」，GM2 12-04）。"""
    import json
    from types import SimpleNamespace as N
    monkeypatch.setattr(sp, "items_path", lambda: tmp_path / "none.jsonl")
    pc = N(columns=[_cc(12, [(0, 100), (100, 200)])], alt_columns=[_cc(12, [(0, 60), (60, 130), (130, 200)], "a1")])
    st = _Store(tmp_path, pc)
    d, _ = sp.draft_from_data("1", 18, 12, store=st)
    assert len(d.cells) == 2 and d.source == "row_segment"               # 收尾没挑备选：主切法
    (tmp_path / "seed_admit").mkdir()
    (tmp_path / "seed_admit" / "p0018.json").write_text(json.dumps({"seed_admit": {"alt_cols": [12]}}), encoding="utf-8")
    d, _ = sp.draft_from_data("1", 18, 12, store=st)
    assert [c["y1"] for c in d.cells] == [60, 130, 200] and "备选" in d.source


def test_draft_keeps_solo_from_row_segment(tmp_path, monkeypatch):
    """起稿自 row_segment：算法切出的單行小注带 jiazhu_solo（以前一律写成 char，MJ 12-04 脉经 2:6:1 第 8 格「木」）。"""
    from types import SimpleNamespace as N
    monkeypatch.setattr(sp, "items_path", lambda: tmp_path / "none.jsonl")
    cc = _cc(1, [(0, 100), (100, 200), (200, 300)])
    cc.cells[1].kind, cc.cells[1].x0 = "jiazhu_solo", 50.0
    d, _ = sp.draft_from_data("2", 6, 1, store=_Store(tmp_path, N(columns=[cc], alt_columns=[])))
    assert [(c["sub"], c["kind"]) for c in d.cells] == [(None, "char"), (None, "jiazhu_solo"), (None, "char")]


def test_lint_cells_nested_note():
    """夹注半行里再夹双行小注（脉经 2:17:1，12-11 起两字母子列 ba／bb）：嵌套格号从嵌套起始格逻辑地数，与外层右行同号不同高，
    不按整列自上而下报；嵌套每行仍要自上而下；临时字段 nested 报错。"""
    J = lambda s, sub, x0, x1, y0, y1, **kw: {"slot": s, "sub": sub, "kind": f"jiazhu_{sub[-1]}", "x0": x0, "x1": x1,
                                              "y0": y0, "y1": y1, **kw}
    cells = [J(1, "a", 100.0, 190.0, 0.0, 150.0), J(2, "a", 116.0, 190.0, 150.0, 330.0), J(3, "a", 100.0, 190.0, 330.0, 480.0),
             J(1, "b", 5.0, 100.0, 0.0, 150.0),
             J(2, "ba", 55.0, 114.0, 150.0, 230.0), J(3, "ba", 57.0, 124.0, 230.0, 330.0),
             J(2, "bb", 5.0, 71.0, 150.0, 230.0), J(3, "bb", 5.0, 62.0, 230.0, 330.0),
             J(4, "b", 5.0, 100.0, 330.0, 480.0)]
    errs, _ = sp.lint_cells(cells)
    assert errs == []
    # 嵌套行自己排反要报
    bad = [dict(c, y0=c["y0"] + 300, y1=c["y1"] + 300) if (c["slot"], c["sub"]) == (2, "bb") else c for c in cells]
    assert any("嵌套小注 bb 行" in p for p in sp.lint_cells(bad)[0])
    # 嵌套两行左右反了要报（ba 是右行）
    swap = [dict(c, x0=60.0, x1=110.0) if c["sub"] == "bb" else dict(c, x0=5.0, x1=50.0) if c["sub"] == "ba" else c for c in cells]
    assert any("ba 在 bb 左边" in p for p in sp.lint_cells(swap)[0])
    # 旧的临时字段 nested、三层子列都报错
    assert any("临时字段 nested" in p for p in sp.lint_cells([dict(cells[0], nested="a")])[0])
    assert any("0–2 个" in p for p in sp.lint_cells([dict(cells[0], sub="aba")])[0])


def test_kind_whole_cell_to_jiazhu_halves():
    cells = _col((0, 100), (100, 200), (200, 300))
    out = sp.apply_edit(cells, ("kind", "2=jiazhu"), CX)
    two = [c for c in out if c["slot"] == 2]
    assert [(c["sub"], c["kind"]) for c in two] == [("a", "jiazhu_a"), ("b", "jiazhu_b")]
    a, b = two
    assert a["x0"] == b["x1"] and a["x1"] > a["x0"] > b["x0"]
    assert (a["y0"], a["y1"]) == (100, 200) == (b["y0"], b["y1"])
    assert len(out) == len(cells) + 1


def test_why_prefers_traceback_last_line_and_says_when_none():
    from guji_manager.jobs.runner import _why
    tb = ["字按通道  RuntimeError: 表头", "Traceback (most recent call last):", '  File "x.py", line 1', "ValueError: 真错"]
    assert _why(tb, 1) == "ValueError: 真错"
    out = _why(["RuntimeError: 字按通道 …表头", "wrong_admit=3"], 3)
    assert out.startswith("返回码 3，无 traceback") and "wrong_admit=3" in out
    assert _why(["✗ 缺文件"], 2) == "✗ 缺文件"


def test_unpin_covers_column_slots_and_dry_run(tmp_path, monkeypatch, capsys):
    import json
    from types import SimpleNamespace

    from guji_manager import cli_seg
    mc, cs = tmp_path / "manual-cells.jsonl", tmp_path / "column-slots" / "items.jsonl"
    cs.parent.mkdir()
    mc.write_text(json.dumps({"id": "008:8:7", "status": "active", "history": []}) + "\n", encoding="utf-8")
    cs.write_text(json.dumps({"id": "008:8:7", "status": "active", "history": []}) + "\n", encoding="utf-8")
    monkeypatch.setattr(sp, "items_path", lambda: mc)
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "verdicts_root", lambda: tmp_path, raising=False)
    monkeypatch.setattr(cli_seg, "_UNPIN_SHARDS", {"manual-cells": None, "column-slots": "column-slots"})
    args = SimpleNamespace(workspace=None, targets=["008:8:7"], why="", write=False, shard="all")
    cli_seg._cmd_unpin(args)
    assert json.loads(cs.read_text())["status"] == "active"           # 干跑不写
    assert "row_segment" in capsys.readouterr().err
    args.write, args.why = True, "实为 25 字大字正文，规则钉错了"
    cli_seg._cmd_unpin(args)
    for f in (mc, cs):
        d = json.loads(f.read_text())
        assert d["status"] == "retired" and d["history"][-1]["why"].startswith("实为")


def test_extent_problem_partial_pin_detected():
    """整列钉只写了列尾一个 blank 格：产物里其余 24 格在钉子范围外，报缺格；整列写全、合并中间格不报（12-23 全上古文 001:121）。"""
    prod = [{"slot": i, "kind": "char" if i < 4 else "blank", "y0": 188.0 * (i - 1), "y1": 188.0 * i} for i in range(1, 26)]
    pin = [{"slot": 25, "kind": "blank", "y0": 4512.0, "y1": 4700.0}]
    msg = sp.extent_problem(pin, prod)
    assert msg and "24 格" in msg and "第 1 格（char）" in msg
    full = [dict(c) for c in prod]
    assert sp.extent_problem(full, prod) is None
    merged = [c for c in full if c["slot"] not in (10, 11)] + [{"slot": 10, "kind": "blank", "y0": 1692.0, "y1": 2068.0}]
    assert sp.extent_problem(merged, prod) is None


def test_extent_problem_middle_gap_detected():
    """首尾在、中间整段格没写（023:145:4：4 个 char 加末格 blank，中间 20 格 blank 丢了）：范围盖住也要报；合并、删一两格不报。"""
    prod = [{"slot": i, "kind": "char" if i < 5 else "blank", "y0": 188.0 * (i - 1), "y1": 188.0 * i} for i in range(1, 26)]
    pin = [dict(c) for c in prod if c["slot"] <= 4 or c["slot"] == 25]
    msg = sp.extent_problem(pin, prod)
    assert msg and "中间缺一整段" in msg and "20 格" in msg
    assert sp.extent_problem([dict(c) for c in prod], prod) is None
    assert sp.extent_problem([c for c in prod if c["slot"] not in (10, 11)], prod) is None      # 删两格：不报
    assert sp.extent_problem([c for c in prod if c["slot"] not in (10, 11, 12)], prod)           # 删三格：报


def test_empty_cell_pin_columns_flags_extra_cells():
    from guji_manager.seg_pin import empty_cell_pin_columns
    def col(n, inked, **kw):
        cells = [{"kind": "char", "ink_ratio": 0.2 if i < inked else 0.0} for i in range(n)]
        return {"col": kw.get("col", 1), "flags": ["roster", "manual_cells"], "cells": cells}
    assert empty_cell_pin_columns([col(13, 5)]) == [(1, 13, 8)]            # 25:5 型：5 个有墨、8 个空
    assert empty_cell_pin_columns([col(13, 13)]) == []                      # 好钉
    assert empty_cell_pin_columns([col(25, 0)]) == []                       # 整列全空（白页／印章）不提
    c = col(13, 5); c["flags"] = []
    assert empty_cell_pin_columns([c]) == []                                # 没套钉的列不看
