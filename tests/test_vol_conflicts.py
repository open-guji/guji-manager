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
