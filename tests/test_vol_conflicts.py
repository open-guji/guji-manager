# -*- coding: utf-8 -*-
from guji_manager.u_migrate import vol_conflicts


def test_coexist_no_alias():
    t = [("02", []), ("2", []), ("3", [])]
    assert vol_conflicts(t, ["02", "2"])["coexist"] == [["02", "2"]]


def test_coexist_with_alias_ok():
    t = [("02", []), ("2", ["02"])]
    assert vol_conflicts(t, ["02"])["coexist"] == []


def test_orphan_and_empty_table():
    t = [("1", ["01"])]
    assert vol_conflicts(t, ["01", "1", "9"])["orphan"] == ["9"]
    assert vol_conflicts([], ["9"]) == {"coexist": [], "orphan": []}


def test_resolve_name_falls_back_on_old_cv(monkeypatch):
    """cv <0.10.35 没有 resolve_volume：resolve_name 过渡兜底同口径（collect-all 还装 0.10.34 时不崩）。"""
    from guji_manager import _cv
    from guji_manager.jobs import book_check as B

    def boom(*a, **k):
        raise AttributeError("resolve_volume")
    monkeypatch.setattr(_cv, "resolve_volume", boom, raising=False)
    books = [("2", []), ("5", ["vol05"])]
    assert B.resolve_name("02", books)[0] == "2" and B.resolve_name("vol05", books)[0] == "5"
    assert B.resolve_name("9", books)[0] is None
