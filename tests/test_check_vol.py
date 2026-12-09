# -*- coding: utf-8 -*-
from guji_manager.u_migrate import vol_check


def test_clean():
    t = [("1", ["01"]), ("2", [])]
    r = vol_check(t, {"01": 3, "1": 2, "2": 1}, ["1", "2"])
    assert not any(r.values())


def test_coexist_and_diff():
    # 脉经式：02.yaml 与 2.yaml 并存、互无 aliases；02 有事件
    t = [("02", []), ("2", [])]
    r = vol_check(t, {"02": 501}, ["2"])
    assert r["coexist"] == ["02 ≡ 2"]
    assert r["diff"] == []          # 02 本身是册名，manager 不并，与 cv 一致


def test_manager_numeric_guess_differs_from_cv():
    # 只有 2.yaml、没写 aliases：manager 按数值把 02 并进 2，cv 不并 → diff
    t = [("2", [])]
    r = vol_check(t, {"02": 7}, ["2"])
    assert r["diff"] and "manager 认作 2，cv 读作 02" in r["diff"][0]


def test_orphan_ledger_no_yaml_and_empty_table():
    t = [("1", ["01"])]
    r = vol_check(t, {"9": 4}, ["1", "7"])
    assert r["orphan"] == ["9（4 条事件）"] and r["ledger_no_yaml"] == ["7"]
    assert not any(vol_check([], {"9": 1}, ["7"]).values())
