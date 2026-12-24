"""□ 占位补字取字：书文格是 a/b 夹注半格时，只认包里同一半格，不退到对半格（12-24 四本试落 63 格 16 格取成对半格字）。"""
import json

from guji_manager.ops.jiazhu_placeholder import scan_vol


def _mk(tmp_path, book_row, pack_chars):
    char = {"pages": [{"page": 1, "columns": [{"col": 4, "cells": [{"a": f"1:4:{book_row}", "c": "□", "u": 7}]}]}]}
    cj = tmp_path / "1.char.json"
    cj.write_text(json.dumps(char), encoding="utf-8")
    pd = tmp_path / "pack" / "char_decide"
    pd.mkdir(parents=True)
    chars = [{"id": f"1:1:4:{k}", "char": c, "admit": a} for k, (c, a) in pack_chars.items()]
    (pd / "p0001.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": chars}]}}), encoding="utf-8")
    return cj, tmp_path / "pack"


def test_half_cell_pending_does_not_borrow_other_half(tmp_path):
    # 本格 1a 包里待审（字空），对半格 1b 已放行「賢」：不能给 1a 取到「賢」
    cj, pk = _mk(tmp_path, "1a", {"1a": ("□", False), "1b": ("賢", True)})
    _, hits, _ = scan_vol(cj, pk)
    assert hits == []


def test_half_cell_takes_own_half_even_if_other_differs(tmp_path):
    cj, pk = _mk(tmp_path, "1b", {"1a": ("曾", True), "1b": ("賢", True)})
    _, hits, _ = scan_vol(cj, pk)
    assert [h[3:5] for h in hits] == [("1b", "賢")]


def test_single_cell_placeholder_still_sees_jiazhu_halves(tmp_path):
    # 书文是单格 □、包是 a/b 半格：仍给 a、b 两个候选（交 JIAZHU_REGION 整区重排）
    cj, pk = _mk(tmp_path, "1", {"1a": ("曾", True), "1b": ("賢", True)})
    _, hits, _ = scan_vol(cj, pk)
    assert sorted(h[3] for h in hits) == ["1a", "1b"]
