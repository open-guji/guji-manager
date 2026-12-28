"""ai_basis 转强制（含 ref_same／machine_same 一律带 cand_scores）只管「新事件写入」：已落字的旧事件在换包、重落、v0.1 首发里按 basis_class 认依据，
不重新过 ai_basis.gate，所以转强制不会让旧事件连带失效、把已落的字退成 □（GM2 12-28 复核 2c0c485f）。"""
from guji_manager import ai_basis, ai_hold
from guji_manager.launch import v01
from guji_manager.swap import booktext as B


def _old_ref_same_row():
    return {"value": "太", "u": 5, "level": "ai", "extra": {"basis_class": "整理本同字", "ref": "太", "cand": "太大"}}   # 没有 cand_scores 的旧事件


def test_old_event_still_backed_when_enforce(monkeypatch):
    monkeypatch.setattr(ai_basis, "mode", lambda today=None: "enforce")
    r = _old_ref_same_row()
    assert v01.is_unbacked_ai_char(r, "太", 5, set()) is False               # 旧事件仍算有依据（不查 cand_scores）
    assert ai_hold.basis_class_backed("整理本同字", "太", ref="太") is True
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:3a", "c": "□", "u": 5}]}]}]}
    assert B._backed_u(old, {"1:1:3a": "太"}, {}) == {5: "太"}                 # 换包 backed_u：不受 enforce 影响


def test_enforce_rejects_only_new_write_without_scores(monkeypatch):
    monkeypatch.setattr(ai_basis, "mode", lambda today=None: "enforce")
    p = {"level": "ai", "v": "confirm", "basis": "ref_same", "basis_class": "整理本同字", "shape": "太", "ref": "太", "cand": "太大", "pair_kind": "无异字"}
    assert ai_basis.gate(p, where="t")            # 新事件缺 cand_scores：转强制后拒写
