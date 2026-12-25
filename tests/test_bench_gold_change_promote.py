"""金标变更重基线放行（CV2 12-25）：_gold_change_ok 的几道条件。"""
import pytest

from guji_manager.bench import publish as P


def _c(n=127, nb=149, why="n 相差超过 10%（本次 127，基线 149）"):
    return {"ok": False, "state": "不可比", "reason": why, "n": n, "n_base": nb}


def _patch(monkeypatch, gold_changed):
    import guji_manager.bench.baseline as B
    monkeypatch.setattr(B, "find", lambda *a, **k: {"dataset": "old", "n": 149})
    monkeypatch.setattr(B, "gold_changed", lambda *a, **k: gold_changed)


def test_needs_flag(monkeypatch):
    _patch(monkeypatch, True)
    with pytest.raises(ValueError, match="不可比"):
        P._gold_change_ok({"bench": "b", "book": "k", "n": 127}, _c(), {}, "v1", None, None)


def test_ok_when_all_conditions_hold(monkeypatch):
    _patch(monkeypatch, True)
    note = P._gold_change_ok({"bench": "b", "book": "k", "n": 127}, _c(), {}, "v1", None, {"n_old_arm": 127})
    assert "149→127" in note


def test_refuses_when_arms_differ(monkeypatch):
    _patch(monkeypatch, True)
    with pytest.raises(ValueError, match="样本数不一致"):
        P._gold_change_ok({"bench": "b", "book": "k", "n": 127}, _c(), {}, "v1", None, {"n_old_arm": 126})


def test_refuses_when_gold_not_changed(monkeypatch):
    _patch(monkeypatch, False)
    with pytest.raises(ValueError, match="金标没变"):
        P._gold_change_ok({"bench": "b", "book": "k", "n": 127}, _c(), {}, "v1", None, {"n_old_arm": 127})


def test_refuses_vol_set_mismatch(monkeypatch):
    _patch(monkeypatch, True)
    with pytest.raises(ValueError, match="册集合"):
        P._gold_change_ok({"bench": "b", "book": "k", "n": 127}, _c(why="册集合不同（本次 1，基线 1,2）"), {}, "v1", None, {"n_old_arm": 127})
