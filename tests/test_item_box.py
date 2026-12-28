"""待审条目顶层 box（CV0 12-23）：新条目带框、已带框的随重切换新框、旧条目单为补框不重写；补框脚本的计划。"""
from guji_manager import waive as _waive
from pathlib import Path

from guji_manager.review import pending_items as P
from guji_manager.ops import item_reframe as R

B1 = {"space": "raw_page_px@top-right", "bbox": [1, 2, 3, 4], "wh": [10, 20], "cells_sha": "s1", "by": "u"}
B2 = {**B1, "bbox": [5, 6, 7, 8], "cells_sha": "s2"}


def _store(tmp_path):
    return P.ItemStore(tmp_path / "1.items.jsonl", "bk", "1")


def _cell(a="11:3:4", c="甲"):
    return {"cell": a, "review": "pending", "why": "x", "cands": [c]}


def test_new_item_gets_box_old_untouched_unless_framed(tmp_path):
    st = _store(tmp_path)
    r = P.reconcile(st, [_cell()], src="pipeline", us={"11:3:4": 7}, boxes={"11:3:4": B1})
    (it,) = st.items.values()
    assert it["box"] == B1 and it["u"] == 7 and r["开"] == ["11:3:4"]
    # 同一轮再对：没变
    assert P.reconcile(st, [_cell()], src="pipeline", us={"11:3:4": 7}, boxes={"11:3:4": B1})["不变"] == 1
    # 重切后框变了：已带框 → 换新框，u、卡号（id）不变
    P.reconcile(st, [_cell()], src="pipeline", us={"11:3:4": 7}, boxes={"11:3:4": B2})
    (it2,) = st.items.values()
    assert it2["box"] == B2 and it2["id"] == it["id"] and it2["u"] == 7 and it2["state"] == "open"


def test_old_item_without_box_not_rewritten_just_for_box(tmp_path):
    st = _store(tmp_path)
    P.reconcile(st, [_cell()], src="pipeline", us={"11:3:4": 7})
    v = next(iter(st.items.values()))["ver"]
    r = P.reconcile(st, [_cell()], src="pipeline", us={"11:3:4": 7}, boxes={"11:3:4": B1})
    (it,) = st.items.values()
    assert "box" not in it and it["ver"] == v and r["不变"] == 1


def test_reframe_plan(tmp_path):
    st = _store(tmp_path)
    P.reconcile(st, [_cell("11:3:4"), _cell("12:1:1"), _cell("13:1:1")], src="pipeline",
                us={"11:3:4": 7, "12:1:1": 8, "13:1:1": 9})
    fr = {7: B1, 8: None}
    todo, same, miss, skip = R.plan(st, "1", None, False, set(), {9},
                                    frame_of=lambda b, u, memo=None, miss=None: (fr.get(u) if u != 9 else B2))
    assert [r["cell"] for r, _ in todo] == ["11:3:4"] and len(miss) == 1 and [r["cell"] for r, _ in skip] == ["13:1:1"]
    # 只补 @alt 页
    todo, *_ = R.plan(st, "1", None, True, set(), set(), frame_of=lambda b, u, memo=None, miss=None: {**B1, "cells_sha": "x@alt3+y"} if u == 7 else B1)
    assert [r["cell"] for r, _ in todo] == ["11:3:4"]


def test_no_u_guard(tmp_path, monkeypatch):
    """册有字格身份账：新条目没 u 不许静默写入（用户 12-23）；put 直接拒，reconcile 不开并报在「无u」里。"""
    monkeypatch.setattr(P, "need_u", lambda ch: True)
    st = _store(tmp_path)
    import pytest
    with pytest.raises(P.NoUError):
        st.put(None, op="open", id="pi_x", cell="1:1:1", state="open", doc={})
    r = P.reconcile(st, [_cell("11:3:4"), _cell("12:1:1")], src="pipeline", us={"11:3:4": 7})
    assert r["开"] == ["11:3:4"] and r["无u"] == ["12:1:1"] and len(st.items) == 1
    assert r["无u明细"][0]["cell"] == "12:1:1" and r["无u明细"][0]["cands"] == "甲" and "身份账" in r["无u明细"][0]["reason"]
    from guji_manager import land
    f = land.write_no_u(tmp_path, "1", "bk", r["无u明细"])
    assert f.read_text(encoding="utf-8").splitlines()[1].split("\t")[:4] == ["bk", "1", "12:1:1", "甲"]
    # 应急放行：开得出来，但条目带记号
    monkeypatch.setattr(P, "need_u", lambda ch: False)
    monkeypatch.setattr(P, "has_ledger", lambda ch: True)
    _waive.grant(monkeypatch, "allow_pending_no_u", "1")
    st2 = _store(tmp_path / "b")
    r2 = P.reconcile(st2, [_cell("12:1:1")], src="pipeline", close_missing=False)
    assert r2["开"] == ["12:1:1"] and next(iter(st2.items.values())).get("no_u_override") is True
    monkeypatch.setattr(P, "need_u", lambda ch: False)
    r = P.reconcile(st, [_cell("12:1:1")], src="pipeline", close_missing=False)
    assert r["开"] == ["12:1:1"] and r["无u"] == []


def test_reconcile_keeps_card_open_when_book_text_still_blank(tmp_path):
    """新单没有这格也不关：书文里仍是 □（三国志 14 的 240 格 close/pipeline 缺口）。"""
    st = _store(tmp_path)
    P.reconcile(st, [_cell("1:1:1"), _cell("1:1:2")], src="pipeline", us={"1:1:1": 1, "1:1:2": 2})
    r = P.reconcile(st, [], src="pipeline", keep_blank={"1:1:1"}, has_basis=lambda r: True)      # 两格都有依据：1:1:2 关，1:1:1 书文仍 □ 照留
    assert r["关"] == ["1:1:2"] and r["留（书文仍□）"] == ["1:1:1"]
    assert {i["cell"]: i["state"] for i in st.items.values()} == {"1:1:1": "open", "1:1:2": "closed"}


def test_cli_blank_cells_none_when_book_text_unreadable(tmp_path):
    """没给书文路径／读不到：返回 None（调用方跳过关卡）；读得到返回 □ 格集合。"""
    import json
    from guji_manager import cli_pending as C
    assert C._blank_cells_in_book_text(None, "ws", "01") is None
    assert C._blank_cells_in_book_text(tmp_path, "988g44mdch", "01") is None
    from guji_manager.online_lists import book_text_dir
    d = Path(book_text_dir(str(tmp_path), "988g44mdch")) / "default"
    d.mkdir(parents=True)
    (d / "01.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "c": "□"}, {"a": "1:1:2", "c": "字"}, {"a": "1:1:3", "c": "□", "fig": ""}]}]}]}), encoding="utf-8")
    assert C._blank_cells_in_book_text(tmp_path, "988g44mdch", "01") == frozenset({"1:1:1"})
