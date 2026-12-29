"""网站提交校验同一规则（`review/submit_guard`）。规则对照 kaiyuanguji-web `lib/proofing.ts` 的 `cutConflict`（PR #1461 之后）。"""
import json

from guji_manager.review import submit_guard as SG

TID = "96mid1ogzk"


def _doc(cells, kind=None):
    col = {"col": 1, "cells": [{"a": a, **({"u": u} if u else {}), "c": "字"} for a, u in cells]}
    if kind:
        col["kind"] = kind
    return {"pages": [{"page": 1, "columns": [col]}]}


def _book(cells):
    return SG.Book(SG.reading_order(_doc(cells)))


def test_same_cell_same_u_passes():
    assert _book([("1:1:1", 5)]).refusal("1:1:1", 5) is None
    assert _book([("1:1:1", 5)]).refusal("21:1:1:1", 5) is None      # 带册前缀


def test_same_cell_other_u_refused():
    b = _book([("64:5:15", 11320), ("64:5:16", 11321)])
    assert b.refusal("64:5:16", 11320) == SG.SAME_CELL
    assert "u11320 64:5:15" in b.describe("64:5:16", 11320)


def test_cell_absent_u_elsewhere_refused_u_absent_passes():
    b = _book([("2:3:12", 54)])
    assert b.refusal("2:3:4", 54) == SG.OTHER_CELL
    assert b.refusal("2:3:4", 99) is None       # 网站：格号与 u 都不在书文里，不算冲突


def test_half_cells_pass_like_website():
    """殿本 21 册 225:1:2：卡是整格号，书文拆成 2a／2b，u 在其中一个半格上。"""
    b = _book([("225:1:2a", 36168), ("225:1:2b", 40000)])
    assert b.refusal("225:1:2", 36168) is None
    assert b.refusal("225:1:2", 40000) is None
    assert b.refusal("225:1:2", 7) is None


def test_no_u_or_slot_without_u_passes():
    b = _book([("1:1:1", None)])
    assert b.refusal("1:1:1", 5) is None
    assert b.refusal("1:1:1", None) is None


def test_char_doc_reads_checkout_and_vol_spellings(tmp_path):
    d = tmp_path / f"Book/{TID[-3]}/{TID[-2]}/{TID[-1]}/{TID}/default"
    d.mkdir(parents=True)
    (d / "21.char.json").write_text(json.dumps(_doc([("1:1:1", 5)])), encoding="utf-8")
    assert SG.load(tmp_path, TID, "021").refusal("1:1:1", 6) == SG.SAME_CELL
    assert SG.load(tmp_path, TID, "22") is None


def test_check_and_why_blocked(tmp_path, capsys):
    d = tmp_path / f"Book/{TID[-3]}/{TID[-2]}/{TID[-1]}/{TID}/default"
    d.mkdir(parents=True)
    (d / "21.char.json").write_text(json.dumps(_doc([("1:1:1", 5), ("1:1:2", 6)])), encoding="utf-8")
    bad = SG.check(SG.load(tmp_path, TID, "21"), [{"id": "a", "cell": "1:1:1", "u": 5}, {"id": "b", "cell": "1:1:2", "u": 5}])
    assert [x["id"] for x in bad] == ["b"] and bad[0]["kind"] == SG.SAME_CELL
    assert len(SG.why_blocked(tmp_path, TID, "21", ["1:1:2"], {"1:1:2": 5}, str)) == 1
    assert SG.why_blocked(tmp_path, TID, "99", ["1:1:2"], {"1:1:2": 5}, str) == []
    assert "没核" in capsys.readouterr().err


def test_pending_add_refuses_unsubmittable(tmp_path, monkeypatch):
    """命令层：书文那格是别的 u → `pending add` 整条拒，一行不写；书文对得上照开。"""
    import argparse

    import pytest

    from guji_manager import cli_pending, u_stamp
    from guji_manager.review import pending_items as P

    monkeypatch.setattr(cli_pending, "_human_for_reopen", lambda *a, **k: {})
    monkeypatch.setattr(cli_pending, "_prior_answers", lambda *a, **k: {})
    monkeypatch.setattr(u_stamp, "_cell_ref", lambda: {"38:1:1:1": 5, "38:1:1:2": 6}.__getitem__)
    bt = tmp_path / "bt"
    d = bt / f"Book/{TID[-3]}/{TID[-2]}/{TID[-1]}/{TID}/default"
    d.mkdir(parents=True)
    (d / "038.char.json").write_text(json.dumps(_doc([("1:1:1", 5), ("1:1:2", 7)])), encoding="utf-8")
    ws = tmp_path / "ws"

    def run(cell):
        sub = argparse.ArgumentParser().add_subparsers()
        cli_pending.add_parser(sub)
        ns = sub.choices["pending"].parse_args(["add", "38", cell, "--data", str(ws), "--text-id", TID, "--chapter", "038", "--by", "t",
                                                "--reason", "ref_ocr_diff", "--book-text", str(bt)])
        return cli_pending.cmd_pending(ns)

    f = P.items_path(ws, TID, "038")
    with pytest.raises(SystemExit, match="网站也交不上"):
        run("1:1:2")
    assert not f.exists()
    assert run("1:1:1") == 0 and f.exists()
