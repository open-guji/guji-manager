from guji_manager.ops import blank_cards_watch as W


def test_diff_reports_only_new_cells():
    base = {"w": {"01": ["1:1:1", "1:1:2"]}}
    now = {"w": {"01": ["1:1:1", "1:1:2", "1:1:3"], "02": ["2:1:1"]}}
    d = W.diff(now, base)
    assert d["w"]["01"]["new"] == ["1:1:3"] and d["w"]["02"]["new"] == ["2:1:1"] and d["w"]["02"]["base"] == 0
    assert W.diff(base, base) == {}


def test_blank_cells_skips_marks():
    doc = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "□"}, {"a": "1:1:2", "c": "□", "fig": ""}, {"a": "1:1:3", "c": "字"}]}]}]}
    assert W.blank_cells(doc) == ["1:1:1"]
