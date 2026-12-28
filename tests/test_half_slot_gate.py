"""夹注整格／半格（:2 对 :2a）同 u 不算挪位（12-28 殿本 21:225；三史账里整格、书文半格 1,600 多格）。"""
from guji_manager.land_web import cell_file_a_mismatch, ledger_cell_mismatch
from guji_manager.ops.uid_book_diff import diff_vol, same_slot
from guji_manager.page_gate import REAL
from guji_manager.uid.ledger import Ledger, make_line


def _char(cells):
    return {"u_max": 100, "pages": [{"page": 5, "columns": [{"col": 1, "cells": [{"a": a, "u": u, "c": "字"} for a, u in cells]}]}]}


def _led(m):
    return Ledger("b", None, [make_line("b", 5, "S", {f"b:{k}": v for k, v in m.items()})])


def _real(res):
    return [r for r in res["rows"] if r[0] in REAL]


def test_same_slot_rules():
    assert same_slot("5:1:2", "5:1:2a") and same_slot("5:1:2b", "5:1:2") and same_slot("5:1:2a", "5:1:2a")
    assert not same_slot("5:1:2a", "5:1:2b") and not same_slot("5:1:2", "5:1:3") and not same_slot("5:1:8", "5:1:12a")


def test_whole_in_ledger_half_in_book_is_not_moved():
    led = _led({"5:1:1": 1, "5:1:2": 2, "5:1:2b": 4})
    res = diff_vol(led, _char([("5:1:1", 1), ("5:1:2a", 2), ("5:1:2b", 4)]))
    assert _real(res) == []


def test_half_in_ledger_whole_in_book_is_not_moved():
    led = _led({"5:1:1": 1, "5:1:2a": 2})
    assert _real(diff_vol(led, _char([("5:1:1", 1), ("5:1:2", 2)]))) == []


def test_real_moves_still_block():
    led = _led({"5:1:1": 1, "5:1:8": 2, "5:1:12a": 3})
    res = diff_vol(led, _char([("5:1:1", 1), ("5:1:8a", 2), ("5:1:8b", 3)]))
    assert "5:1:8b" in [r[1] for r in _real(res) if r[0] == "U_MOVED"]                    # 12a→8b 换格号：仍拦
    led = _led({"5:1:2a": 2})
    assert _real(diff_vol(led, _char([("5:1:2b", 2)]))) != []                                 # 半格互换：仍拦


def test_cell_gates_pass_same_slot_and_block_others():
    assert ledger_cell_mismatch({"u": 2}, "5:1:2a", {2: "5:1:2"}) is None
    assert ledger_cell_mismatch({"u": 2}, "5:1:3", {2: "5:1:2"}) is not None
    assert cell_file_a_mismatch({"item": "cell-1", "a": "b:5:1:2", "u": 2}, "5:1:2a") is None
    assert cell_file_a_mismatch({"item": "cell-1", "a": "b:5:1:9", "u": 2}, "5:1:2a") is not None


def test_one_u_in_ledger_two_us_in_book_still_blocks():
    """账上整格 :2 一个 u，书文同一处 :2a、:2b 各有自己的 u：不是写法不同，不能放过页闸。"""
    led = _led({"5:1:1": 1, "5:1:2": 2})
    res = diff_vol(led, _char([("5:1:1", 1), ("5:1:2a", 2), ("5:1:2b", 7)]))
    assert _real(res)                                        # 2b 的 u7 账里没发过
    led = _led({"5:1:1": 1, "5:1:2": 2, "5:1:9": 7})
    res = diff_vol(led, _char([("5:1:1", 1), ("5:1:2a", 2), ("5:1:2b", 7)]))
    assert any(r[0] == "U_MOVED" for r in _real(res))        # u7 账在别格：挪位


def test_two_us_in_ledger_one_u_in_book_still_blocks():
    """反过来：账两半各有 u，书文并成一整格只有其中一个 u。"""
    led = _led({"5:1:1": 1, "5:1:2a": 2, "5:1:2b": 3})
    res = diff_vol(led, _char([("5:1:1", 1), ("5:1:2", 2)]))
    assert any(r[0] == "U_MOVED" and r[1] == "5:1:2" for r in _real(res))


def test_fix_lines_names_pages_and_command():
    from collections import Counter
    from guji_manager import page_gate as PG
    bad = {161: {"n": 3, "classes": Counter({"CELL_U_DIFF": 2, "U_MOVED": 1})}, 213: {"n": 1, "classes": Counter({"U_RETIRED_REUSED": 1})}}
    ls = PG.fix_lines("05", bad)
    assert "第 161 页" in ls[0] and "CELL_U_DIFF×2" in ls[0] and "--allow-gone" in ls[0]
    assert "第 213 页" in ls[1] and "不许复活" in ls[1]
    assert ls[-1].endswith("--pages 161,213")
