"""临时闸（GM2 12-22，CV0）：备选切法列的裁决不进字形库（书文照常落），主切法列不受影响。"""
from __future__ import annotations
from guji_manager import waive as _waive

import sqlite3

import cv2
import numpy as np
import pytest

import open_guji_cv.steps  # noqa: F401
from open_guji_cv.clustering.glyph_db import GlyphDB
from open_guji_cv.feedback.events import EventTarget
from guji_manager.feedback import consumers
from guji_manager.feedback.consumers import glyphdb_admit

from helpers import make_event_h as make_event

BOOK = "abook"
KEY = f"{BOOK}:1:1:1"


def _ev(shape="第", stamp=None):
    return make_event("b", 1, "confirm", EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK,
                                                     page=1, col=1, slot=1,
                                                     anchor={"page_sha": stamp} if stamp else None),
                      {"v": "confirm", "shape": shape}, ts="2026-12-22T00:00:00Z")


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    p = tmp_path / "g.db"
    GlyphDB(p).close()
    return p


def _n(p) -> int:
    c = sqlite3.connect(p)
    try:
        return c.execute("SELECT count(*) FROM admissions").fetchone()[0]
    finally:
        c.close()


def test_alt_column_skipped_and_listed(db, monkeypatch):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "resolve_patch_key", lambda book, key, store=None: key + "alt")
    r = glyphdb_admit([(_ev(), None)], db_path=str(db))
    assert r.alt_cut == 1 and len(r.alt_cut_keys) == 1 and r.alt_cut_keys[0].startswith(KEY) and _n(db) == 0
    assert r.to_dict()["alt_cut"] == 1


def test_main_column_not_gated(db, monkeypatch):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "resolve_patch_key", lambda book, key, store=None: key)
    r = glyphdb_admit([(_ev(), None)], db_path=str(db))
    assert r.alt_cut == 0 and r.alt_cut_keys == []


def test_gate_switch_off(db, monkeypatch):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "resolve_patch_key", lambda book, key, store=None: key + "alt")
    _waive.test_off(monkeypatch, "GUJI_GLYPH_ALT_GATE")
    assert glyphdb_admit([(_ev(), None)], db_path=str(db)).alt_cut == 0


def _resolver(monkeypatch, alt):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "resolve_patch_key", lambda book, key, store=None: key + "alt" if alt else key)


def test_stamp_main_then_now_alt_skipped(db, monkeypatch):
    _resolver(monkeypatch, True)
    r = glyphdb_admit([(_ev(stamp="abc+def"), None)], db_path=str(db))      # 判字时无 @alt（主切法）、现在备选
    assert r.alt_cut == 1


def test_stamp_alt_then_now_main_skipped(db, monkeypatch):
    _resolver(monkeypatch, False)
    r = glyphdb_admit([(_ev(stamp="abc@alt1,3+def"), None)], db_path=str(db))   # 判字时第 1 列备选、现在主切法
    assert r.alt_cut == 1


def test_stamp_alt_same_as_now_not_skipped(db, monkeypatch):
    _resolver(monkeypatch, True)
    r = glyphdb_admit([(_ev(stamp="abc@alt1+def"), None)], db_path=str(db))
    assert r.alt_cut == 0


def test_stamp_main_same_as_now_not_skipped(db, monkeypatch):
    _resolver(monkeypatch, False)
    assert glyphdb_admit([(_ev(stamp="abc+def"), None)], db_path=str(db)).alt_cut == 0


def test_stamp_alt_cols():
    from guji_manager.feedback.consumers import stamp_alt_cols
    assert stamp_alt_cols("a@alt10,11+b") == {10, 11} and stamp_alt_cols("a+b") == set() and stamp_alt_cols(None) is None


def test_cells_drift_skipped_without_binding(db, monkeypatch):
    import guji_manager._cv as cv
    _resolver(monkeypatch, False)
    monkeypatch.setattr(cv, "ProductStore", lambda *a, **k: object(), raising=False)
    monkeypatch.setattr(cv, "page_state", lambda b, p, st: ("NEWSHA", "x"), raising=False)
    r = glyphdb_admit([(_ev(stamp="OLDSHA+def"), None)], db_path=str(db))
    assert r.alt_cut == 1 and "切分已换版" in r.alt_cut_keys[0]


def test_cells_same_sha_not_skipped(db, monkeypatch):
    import guji_manager._cv as cv
    _resolver(monkeypatch, False)
    monkeypatch.setattr(cv, "ProductStore", lambda *a, **k: object(), raising=False)
    monkeypatch.setattr(cv, "page_state", lambda b, p, st: ("SAME", "x"), raising=False)
    assert glyphdb_admit([(_ev(stamp="SAME+def"), None)], db_path=str(db)).alt_cut == 0


def test_cells_drift_but_bound_not_skipped():
    from guji_manager.feedback import consumers as c
    e = _ev(stamp="OLD+def")
    assert c._cells_drift(e, BOOK, 1, True) is None
    assert c.stamp_cells_sha("a@alt1,2+b") == "a" and c.stamp_cells_sha(None) is None


def test_table_col_held_not_in_lib(db, monkeypatch):
    _resolver(monkeypatch, False)
    key = f"{BOOK}:1:1010101:1"
    e = make_event("b", 1, "confirm", EventTarget(step="seed_admit", unit="cell", key=key, book=BOOK,
                                                  page=1, col=1010101, slot=1),
                   {"v": "confirm", "shape": "第"}, ts="2026-12-22T00:00:00Z")
    r = glyphdb_admit([(e, None)], db_path=str(db))
    assert r.table_hold == 1 and r.table_hold_keys == [key] and r.no_lib == 1 and _n(db) == 0
    assert r.to_dict()["table_hold"] == 1
    # 正文列不受影响（不计挂起）
    assert glyphdb_admit([(_ev(), None)], db_path=str(db)).table_hold == 0
