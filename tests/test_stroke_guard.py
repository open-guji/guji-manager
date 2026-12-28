from guji_manager.jobs import stroke_guard as SG
from guji_manager.jobs.submit_gate import GateResult


def run(frm, have, n):
    res = GateResult()
    SG.check({"steps": {"from": frm}}, "ws", "35", lambda rel: have, res, flag_pages=lambda ws, v: n)
    return res


def test_blocks_partial_rerun_with_flags_and_no_table():
    r = run("row_segment", False, 4)
    assert r.problems and "stroke_move" in r.problems[0] and "corpus/stroke_moves/35.jsonl" in r.problems[0]


def test_full_run_not_blocked():
    assert not run(None, False, 4).problems
    assert not run("border_detect", False, 4).problems


def test_table_in_db_or_no_flags_passes():
    assert not run("row_segment", True, 4).problems
    assert not run("row_segment", False, 0).problems


def test_unreadable_only_warns():
    r = run("row_segment", None, 4)
    assert not r.problems and r.warnings
    r = run("row_segment", False, None)
    assert not r.problems and r.warnings


def test_has_flag_only_in_flags_list():
    assert SG._has_flag({"cells": {"alt_columns": [{"flags": ["x", "stroke_move_up"]}]}})
    assert not SG._has_flag({"cells": {"columns": [{"flags": ["other"]}], "note": "stroke_move"}})
