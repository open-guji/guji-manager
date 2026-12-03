"""待审条目 u 在账闸（GM4 12-03，殿本 38:66 待审错位）：超 u_max、gone、格号不一致、正常。"""
import json

import pytest

from guji_manager import land
from guji_manager import pending_u_gate as G
from guji_manager.review import pending_items as P


def _ledger(root, chap, rows):
    """rows：[(页, {格号: u}, lineage)]；账 u_max＝map 与 lineage 里最大的。"""
    root.mkdir(parents=True, exist_ok=True)
    with open(root / f"{chap}.jsonl", "w", encoding="utf-8") as f:
        for i, (page, m, lin) in enumerate(rows):
            f.write(json.dumps({"id": f"uid-vol{chap}-p{page}-{i}", "kind": "uid_ledger", "v": 1, "book": f"vol{chap}",
                                "page": page, "cells_sha": "x", "map": {f"vol{chap}:{k}": u for k, u in m.items()},
                                "lineage": lin}) + "\n")


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    _ledger(d / "feedback" / "uid", "38", [
        (5, {"5:5:1": 10037, "5:9:1a": 10041}, []),
        (4, {"4:1:1": 10, "4:1:2": 11, "4:1:3": 12}, [{"u": 99, "gone": True}, {"u": 98, "into": 10}]),
        (6, {"6:1:1": 40919}, []),
    ])
    return d


def _item(cell, u, state="open", iid=None):
    return {"id": iid or f"i-{cell}", "cell": cell, "u": u, "state": state, "ver": 1}


def _reasons(data, items):
    p = data / "feedback" / "lists" / "pending" / "t" / "38.items.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in items), encoding="utf-8")
    return {v["cell"]: v["why"] for v in G.check_file(p, data / "feedback" / "uid")}


def test_normal_passes(data):
    assert _reasons(data, [_item("4:1:1", 10), _item("5:5:1", 10037), _item("6:1:1", 40919)]) == {}


def test_over_u_max(data):
    assert _reasons(data, [_item("4:1:1", 40963)]) == {"4:1:1": G.OVER_MAX}


def test_gone_and_into(data):
    got = _reasons(data, [_item("4:1:1", 99), _item("4:1:2", 98)])
    assert got == {"4:1:1": G.GONE, "4:1:2": G.GONE}


def test_cell_mismatch(data):
    # 殿本 38 的情形：u10037 在账里但对应 5:5，条目写成 5:6
    assert _reasons(data, [_item("5:6", 10037), _item("4:1:1", 11)]) == {"5:6": G.MISMATCH, "4:1:1": G.MISMATCH}


def test_only_open_with_u_and_latest_version(data):
    bad = _item("4:1:1", 40963, iid="a")
    ok = {**bad, "ver": 2, "u": 10}
    assert _reasons(data, [bad, ok]) == {}                       # 最后一版才算
    assert _reasons(data, [_item("4:1:1", 40963, state="withdrawn"), _item("4:1:2", None)]) == {}


def test_no_ledger_not_checked(tmp_path):
    p = tmp_path / "d" / "feedback" / "lists" / "pending" / "t" / "77.items.jsonl"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(_item("1:1:1", 999999)) + "\n", encoding="utf-8")
    assert G.check_file(p, tmp_path / "d" / "feedback" / "uid") == []


def test_check_changed_reports_path_and_line(data):
    _reasons(data, [_item("4:1:1", 10), _item("4:1:2", 40963)])
    rel = "feedback/lists/pending/t/38.items.jsonl"
    got = G.check_changed(data, [rel, "feedback/lists/web/x.jsonl", "books/38.yaml"])
    assert [(v["path"], v["line"], v["why"]) for v in got] == [(rel, 1, G.OVER_MAX)]       # 行号 0 起，同库表 src_line
    assert "40963" in G.message(got) and "--allow-unledgered" in G.message(got)


def test_land_apply_refuses_unledgered_u(data, tmp_path, monkeypatch):
    st = P.ItemStore(data / "feedback" / "lists" / "pending" / "t" / "038.items.jsonl", "t", "038")
    P.reconcile(st, [{"cell": "4:1:1", "why": "R01", "review": "pending", "c": "字", "u": 10}], src="seed")
    st.save()
    ws = tmp_path / "ws"
    monkeypatch.setattr("guji_manager.datastore.workcopy.data_dir", lambda w: data)
    monkeypatch.setattr(land, "APPLY_READY", True)
    monkeypatch.setattr("guji_manager.u_stamp.u_map", lambda book, cells: {c: 40963 for c in cells})
    monkeypatch.setattr(land, "current_main", lambda *a, **k: "x")
    res = {"cells": [{"cell": "4:1:1", "why": "R01", "review": "pending", "c": "字"},
                     {"cell": "4:1:2", "why": "R01", "review": "pending", "c": "字"}], "fps": {}}
    kw = dict(text_id="t", chapter="038", res=res, by="t", sync=False)
    plan = land.land(ws, "38", apply=False, **kw)                 # 只出计划：报但不拒
    assert plan.get("u_violations")
    with pytest.raises(SystemExit, match="u 与字格身份账对不上"):
        land.land(ws, "38", apply=True, **kw)
    monkeypatch.setattr(land, "apply_changes", lambda *a, **k: {})
    land.land(ws, "38", apply=True, allow_unledgered=True, **kw)  # 逃生口
