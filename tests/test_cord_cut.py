"""给现有 cord 补切缝折线：只加 cut，核不过的跳过，别的不动。"""
import json

import pytest

from guji_manager import cord_cut as CC
from guji_manager.formats.guji_char_cord import dumps

CUT = {"t": [[0.0, 1.0], [10.0, 2.0]], "b": [[0.0, 9.0], [10.0, 9.0]]}


def _cord(**page_extra):
    page = {"page": 1, "image": {"sha256": "raw"}, "cells": [
        {"a": "1:2:1", "box": [1, 2, 3, 4]}, {"a": "1:2:2", "box": [1, 8, 3, 4], "u": 7},
        {"a": "1:2:3a", "box": [5, 5, 2, 2]}], **page_extra}
    return {"$schema": "x", "pages": [page]}


def _geo(boxes, why=None):
    return lambda cpage: (why, boxes, {k: CUT for k in boxes})


def test_adds_only_cut_and_skips_changed_box():
    raw = dumps(_cord())
    out, rep = CC.backfill(raw, _geo({(2, 1, ""): [1, 2, 3, 4], (2, 2, ""): [1, 9, 3, 4]}), dumps)
    new = json.loads(out)
    assert new["pages"][0]["cells"][0].pop("cut") == CUT
    assert new == json.loads(raw)
    assert rep["cells_added"] == 1 and rep["cells_not_added"] == {"框与现行不同": 1}


def test_existing_cut_is_kept_and_rerun_is_noop():
    raw = dumps(_cord())
    geo = _geo({(2, 3, "a"): [5, 5, 2, 2]})
    out, _ = CC.backfill(raw, geo, dumps)
    again, rep = CC.backfill(out, geo, dumps)
    assert again == out and rep["cells_added"] == 0 and rep["cells_not_added"] == {"原已有 cut": 1}


def test_skipped_page_is_listed():
    raw = dumps(_cord())
    out, rep = CC.backfill(raw, _geo({}, why="产物已换（row_segment）"), dumps)
    assert out == raw and rep["pages_skipped"] == {"产物已换（row_segment）": [1]}


def test_refuses_when_layout_would_change():
    with pytest.raises(CC.Refused):
        CC.backfill(json.dumps(_cord()), _geo({}), dumps)


def test_page_reason():
    shas = {s: s for s in CC.PROV_STEPS}
    page = {"page": 1, "image": {"sha256": "raw"}, "producers": {"cv": {"products_sha": dict(shas)}}}
    assert CC.page_reason(page, shas, "raw", None) is None
    assert CC.page_reason(page, {**shas, "row_segment": "new"}, "raw", None) == "产物已换（row_segment）"
    assert CC.page_reason({**page, "cells_sha": "a"}, shas, "raw", "b") == "cells_sha 与现行不同"
    assert CC.page_reason(page, shas, "other", None) == "页图不是 CV 原图"
