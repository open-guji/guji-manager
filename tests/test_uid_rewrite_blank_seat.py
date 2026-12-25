"""rewrite-from-book-text：包多出的空位格（slot<0）不算不一致；账里的空位号留原址；包多出实格仍拒（GM2 12-25，后汉书32 p51）。"""
from types import SimpleNamespace as NS

from guji_manager.uid.ledger import Ledger, make_line
from guji_manager.uid.rewrite import plan

B = "28"


def _led(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "OLDSHA", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11, f"{B}:5:2:-1": 12},
                          boxes={f"{B}:5:2:1": [0, 0, 5, 5], f"{B}:5:2:2": [0, 9, 5, 5], f"{B}:5:2:-1": [0, 20, 5, 5]})])
    return Ledger.load(B, tmp_path)


def _char():
    return {"pages": [{"page": 5, "columns": [{"col": 2, "cells": [
        {"a": "5:2:1", "u": 10, "c": "甲"}, {"a": "5:2:2", "u": 11, "c": "乙"}]}]}], "u_max": 12}


def _cut(ids):
    return NS(stale=None, cells_sha="NEWSHA", cells=[NS(id=i) for i in ids],
              boxes={i: [1, 1, 5, 5] for i in ids})


def test_blank_seat_extra_kept_in_place(tmp_path):
    led = _led(tmp_path)
    # 包比书文多两个空位格：5:2:-1（账里已有号 12，书文没有）、5:3:-1（账里没有）
    cut = _cut([f"{B}:5:2:1", f"{B}:5:2:2", f"{B}:5:2:-1", f"{B}:5:3:-1"])
    r = plan(led, _char(), {5: cut}, [5])
    assert r["skip"] == {} and r["probs"] == [], r
    d = r["lines"][0]
    assert d["map"][f"{B}:5:2:-1"] == 12 and d["map"][f"{B}:5:2:1"] == 10
    assert not any(x.get("gone") for x in d["lineage"])               # 12 不退役
    assert set(d["boxes"]) == set(d["map"])                           # boxes 只留 map 里的格
    assert d["cells_sha"] == "NEWSHA"
    assert r["stat"][5]["号变"] == 0 and r["stat"][5]["包空位格忽略"] == 2


def test_real_extra_cell_still_rejected(tmp_path):
    led = _led(tmp_path)
    cut = _cut([f"{B}:5:2:1", f"{B}:5:2:2", f"{B}:5:2:-1", f"{B}:5:2:3"])   # 多出 slot=3 的实格
    r = plan(led, _char(), {5: cut}, [5])
    assert 5 in r["skip"] and r["lines"] == []
