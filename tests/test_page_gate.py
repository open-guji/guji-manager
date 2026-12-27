"""页闸（page_gate）：按页跳过账与书文错位页。"""
from guji_manager import page_gate as G


def _led(vol, pages):
    # pages: {页: {"页:列:格": u}}
    lines = [{"kind": "uid_ledger", "page": pg, "map": {f"{vol}:{k}": u for k, u in m.items()}, "ts": "2026-12-24T00:00:00Z"}
             for pg, m in pages.items()]
    return G.ledger_from_lines(vol, lines)


def _char(cells):
    pages = {}
    for a, c, u in cells:
        pages.setdefault(int(a.split(":")[0]), []).append({"a": a, "c": c, "u": u})
    return {"u_max": 100, "pages": [{"page": p, "columns": [{"cells": cs}]} for p, cs in sorted(pages.items())]}


def test_bad_page_only_blocks_that_page():
    led = _led("30", {1: {"1:1:1": 1, "1:1:2": 2}, 2: {"2:1:1": 3, "2:1:2": 4}})
    char = _char([("1:1:1", "甲", 1), ("1:1:2", "乙", 2), ("2:1:1", "丙", 4), ("2:1:2", "丁", 3)])   # 第 2 页 u 互换
    bad, note = G.gate_vol("30", led, char)
    assert set(bad) == {2} and bad[2]["n"] == 2 and not note
    keep, held = G.apply_to_cells({"1:1:1": 1, "2:1:1": 2}, bad)
    assert keep == {"1:1:1": 1} and held == {2: ["2:1:1"]}


def test_clean_book_all_pass():
    led = _led("30", {1: {"1:1:1": 1}})
    assert G.gate_vol("30", led, _char([("1:1:1", "甲", 1)]))[0] == {}


def test_missing_char_skips_vol_no_ledger_not_gated(monkeypatch):
    assert G.gate_vol("30", _led("30", {1: {"1:1:1": 1}}), None)[0] is None
    bad, note = G.gate_vol("30", None, _char([("1:1:1", "甲", 1)]))
    assert bad == {} and "无身份账" in note


def test_no_off_switch(monkeypatch):
    """全局关闭口已删（GM3 12-27）：旧 env 设了也不关闸。"""
    monkeypatch.setenv("GUJI_PAGE_GATE_OFF", "1")
    led = _led("30", {1: {"1:1:1": 1}})
    assert G.gate_vol("30", led, _char([("1:1:1", "甲", 9)]))[0] != {}
