"""夹注半格 §25 闸：swap（is_unbacked_ai_char→merge_chars）与 collect.ai_ruling_chars 共用 ai_hold.jiazhu_ai_allowed（GM3 12-27，0.8.199）。"""
import json

from guji_manager import collect
from guji_manager.launch import v01
from guji_manager.swap import booktext as B

CTX = {"L": "前文前文前", "R": "后文后文后"}
REF_ONLY = {"ctx": CTX, "ref": "太", "machine": "太", "basis_class": "整理本同字"}
S25 = {**REF_ONLY, "basis": "wenyi_2lu", "routes": [{"char": "太", "conf": "high"}] * 2}


def _row(key, extra):
    return {"kind": "confirm", "unit": "cell", "u": 5, "value": "太", "cell_key": key, "extra": json.dumps(extra)}


def _mk(c):
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:3a", "c": c, "u": 5}]}]}]}


def _swap(row, cur="□"):
    unb = {5: "太"} if v01.is_unbacked_ai_char(row, "太", 5, set()) else None
    new = _mk("太")
    rep = B.merge_chars(_mk(cur), new, [{"old": "1:1:3a", "new": "1:1:3a", "kind": "对上"}], unbacked_ai=unb, backed_u={} if unb else {5: "太"}, held_ruling={})   # 依据＝事件合法（没被判无依据）才进 backed_u，同 swap 实流程
    return new["pages"][0]["columns"][0]["cells"][0]["c"], rep


def test_swap_ref_only_jiazhu_blank_not_filled():
    """负例：书文□的夹注半格，AI 事件只有整理本同字、没有 §25 证据 → 新包的字不落，留 □。"""
    c, rep = _swap(_row("1:1:3:3a", REF_ONLY))
    assert c == "□" and rep["ai_unbacked"]


def test_swap_s25_jiazhu_blank_filled():
    c, _ = _swap(_row("1:1:3:3a", S25))
    assert c == "太"


def test_swap_whole_cell_not_affected():
    """整格（非夹注）有合法 basis_class 的照旧落。"""
    c, _ = _swap(_row("1:1:3:3", REF_ONLY))
    assert c == "太"


def test_swap_keeps_existing_text_char():
    """书文已有实字：保现字的行为不变。"""
    c, _ = _swap(_row("1:1:3:3a", REF_ONLY), cur="大")
    assert c == "大"


def test_collect_ai_ruling_chars_drops_jiazhu(monkeypatch):
    monkeypatch.setattr(collect, "_ai_ruling_chars_raw", lambda *a, **k: ({"1:1:3a": ("太", "AI"), "1:1:3": ("太", "AI")}, []))
    out, notes = collect.ai_ruling_chars("x", "bk", norm={})
    assert "1:1:3a" not in out and "1:1:3" in out and any("夹注" in n for n in notes)
