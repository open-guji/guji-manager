"""Unit tests for ghost_u_jump check in guji_manager.recut_precheck (U7 companion)."""
from __future__ import annotations

import json
from pathlib import Path

from guji_manager import recut_precheck as R


def test_qtw_087_112_5_8_ghost_u_jump():
    cells = [
        {"a": "112:5:6", "c": "八", "u": 21916},
        {"a": "112:5:7", "c": "口", "u": 21917},
        {"a": "112:5:8", "c": "剖", "u": 37545},
        {"a": "112:5:9", "c": "問", "u": 21918},
        {"a": "112:5:10", "c": "訊", "u": 21920},
    ]
    hits = R.ghost_u_jumps(cells, book="995ejelvk0", vol="087")
    assert len(hits) == 1
    assert hits[0] == {
        "kind": "ghost_u_jump",
        "book": "995ejelvk0",
        "vol": "087",
        "cell": "112:5:8",
        "u": 37545,
        "char": "剖",
        "prev_cell": "112:5:7",
        "prev_u": 21917,
        "next_cell": "112:5:9",
        "next_u": 21918,
    }


def test_qtw_107_1_1_10_ghost_u_jump():
    cells = [
        {"a": "1:1:8", "c": "百", "u": 8},
        {"a": "1:1:9", "c": "十", "u": 9},
        {"a": "1:1:10", "c": "一", "u": 29099},
        {"a": "1:1:11", "c": "五", "u": 10},
        {"a": "1:1:12", "c": "目", "u": 11},
    ]
    hits = R.ghost_u_jumps(cells, book="995ejelvk0", vol="107")
    assert len(hits) == 1
    h = hits[0]
    assert h["cell"] == "1:1:10"
    assert h["u"] == 29099
    assert h["prev_u"] == 9
    assert h["next_u"] == 10
    assert h["char"] == "一"


def test_normal_ab_jiazhu_continuity_ignored():
    # Continuous u stream across a -> b boundary (real QTW 001:36:2 layout)
    continuous = [
        {"a": "36:2:25a", "c": "務", "u": 295},
        {"a": "36:2:26a", "c": "翰", "u": 296},
        {"a": "36:2:1b", "c": "林", "u": 297},
        {"a": "36:2:2b", "c": "院", "u": 298},
    ]
    assert R.ghost_u_jumps(continuous) == []

    # Interleaved a/b sub-cell pairs with separate u ranges (>100 apart)
    interleaved = [
        {"a": "10:3:5a", "c": "經", "u": 500},
        {"a": "10:3:5b", "c": "註", "u": 700},
        {"a": "10:3:6a", "c": "筵", "u": 501},
        {"a": "10:3:6b", "c": "曰", "u": 701},
    ]
    assert R.ghost_u_jumps(interleaved) == []


def test_ghost_inside_single_subcolumn_still_caught():
    cells = [
        {"a": "36:2:1b", "c": "林", "u": 297},
        {"a": "36:2:2b", "c": "一", "u": 29999},
        {"a": "36:2:3b", "c": "院", "u": 298},
    ]
    hits = R.ghost_u_jumps(cells, vol="036")
    assert [h["cell"] for h in hits] == ["36:2:2b"]


def test_thresholds_and_invalid_u_skipped():
    cells = [
        {"a": "1:1:1", "c": "甲", "u": 100},
        {"a": "1:1:2", "c": "乙", "u": 200},  # jump == 100 (not > 100)
        {"a": "1:1:3", "c": "丙", "u": 102},  # gap == 2
        {"a": "1:1:4", "c": "丁", "u": True},  # bool ignored
        {"a": "1:1:5", "c": "戊", "u": 103},
        {"a": "1:1:6", "c": "己", "u": 999},  # gap 105 - 103 = 2, jump > 100 -> caught
        {"a": "1:1:7", "c": "庚", "u": 105},
        {"a": "1:1:8", "c": "辛", "u": 106},
        {"a": "1:1:9", "c": "壬", "u": 1200},  # gap 109 - 106 = 3 (> 2) -> ignored
        {"a": "1:1:10", "c": "癸", "u": 109},
    ]
    hits = R.ghost_u_jumps(cells)
    assert [h["cell"] for h in hits] == ["1:1:6"]


def test_run_reports_ghost_u_jump_as_warning_without_failing(tmp_path: Path, capsys):
    char_file = tmp_path / "087.char.json"
    doc = {
        "book_id": "995ejelvk0",
        "volume": 87,
        "pages": [
            {
                "page": 112,
                "columns": [
                    {
                        "col": 5,
                        "cells": [
                            {"a": "112:5:7", "c": "口", "u": 21917},
                            {"a": "112:5:8", "c": "剖", "u": 37545},
                            {"a": "112:5:9", "c": "問", "u": 21918},
                        ],
                    }
                ],
            }
        ],
    }
    char_file.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    # Passed via char_jsons: warns (exit 0), reports exact address & u
    rc = R.run(None, ["995ejelvk0"], rows=[], cfgs={"995ejelvk0": {"id": "995ejelvk0"}}, products=tmp_path, char_jsons=[char_file])
    out = capsys.readouterr().out
    assert rc == 0
    assert "ghost_u_jump" in out
    assert "087:112:5:8" in out
    assert "u=37545" in out
    assert "21917→21918" in out

    # Passed via char_cells dict
    rc2 = R.run(
        None,
        ["995ejelvk0"],
        rows=[],
        cfgs={"995ejelvk0": {"id": "995ejelvk0"}},
        products=tmp_path,
        char_cells={"107": [
            {"a": "1:1:9", "c": "十", "u": 9},
            {"a": "1:1:10", "c": "一", "u": 29099},
            {"a": "1:1:11", "c": "五", "u": 10},
        ]},
    )
    out2 = capsys.readouterr().out
    assert rc2 == 0
    assert "107:1:1:10" in out2
    assert "u=29099" in out2
