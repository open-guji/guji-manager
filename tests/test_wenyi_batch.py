"""wenyi-batch：gate 汇总两路盲判；ctx-ruling --wenyi-2lu 不再提示「只有一路」。"""
import argparse, json
from guji_manager import wenyi_batch, ctx_ruling


def _mk(tmp_path, A, B):
    (tmp_path / "ctx.json").write_text(json.dumps([{"vol": "001", "cell": "001:1:1:1", "u": 1}, {"vol": "001", "cell": "001:1:1:2", "u": 2}]))
    (tmp_path / "outA.json").write_text(json.dumps(A)); (tmp_path / "outB.json").write_text(json.dumps(B))


def _r(i, ch, conf="high", both=0, isname=0):
    return {"idx": i, "char": ch, "conf": conf, "both": both, "isname": isname, "why": "x"}


def test_gate(tmp_path):
    _mk(tmp_path, [_r(0, "己"), _r(1, "已")], [_r(0, "己"), _r(1, "已", both=1)])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="己已巳", require_machine=False)) == 0
    g = json.loads((tmp_path / "gate.json").read_text())
    assert [x["same"] for x in g] == [True, False]


def test_gate_missing_idx(tmp_path):
    _mk(tmp_path, [_r(0, "己")], [_r(0, "己"), _r(1, "已")])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="", require_machine=False)) == 2


def test_wenyi_2lu_no_one_path_note():
    rows = [{"id": "066:194:1:1", "char": "己", "conf": "high", "why": ""}]
    win = {"066:194:1:1": ("a", "b", "己")}
    _, n1 = ctx_ruling.build_events(rows, win, batch="t", subclass="A", model="m")
    ev, n2 = ctx_ruling.build_events(rows, win, batch="t", subclass="A", model="m", wenyi_2lu=True)
    assert any("只有一路" in x for x in n1) and not any("只有一路" in x for x in n2)
    assert ev[0].payload["ev"] == ["wenyi"] and ev[0].payload["ab"] == ["己", "己"]


def test_prep_adds_vol_to_cell(tmp_path):
    """pending-stats 的 cells.tsv 只有「页:列:格」：prep 补成「册:页:列:格」，否则 finish 写 rel.tsv 报「要格号<TAB>字」。"""
    bt = tmp_path / "bt"; bt.mkdir()
    cells = [{"a": f"1:1:{i}", "c": "汩", "u": i} for i in range(1, 6)]
    (bt / "065.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}))
    cj = tmp_path / "cells.json"
    cj.write_text(json.dumps([{"vol": "065", "cell": "1:1:3", "u": 3}]))
    d = tmp_path / "run"
    a = argparse.Namespace(dir=str(d), cells=str(cj), book_text=str(bt), cand="汩汨", width=2)
    assert wenyi_batch.prep(a) == 0
    assert json.loads((d / "ctx.json").read_text())[0]["cell"] == "065:1:1:3"
