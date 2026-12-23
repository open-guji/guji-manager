"""待审条目顶层 box（CV0 12-23）：新条目带框、已带框的随重切换新框、旧条目单为补框不重写；补框脚本的计划。"""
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
    monkeypatch.setattr(P, "need_u", lambda ch: False)
    r = P.reconcile(st, [_cell("12:1:1")], src="pipeline", close_missing=False)
    assert r["开"] == ["12:1:1"] and r["无u"] == []
