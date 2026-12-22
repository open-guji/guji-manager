"""临时闸（GM2 12-22，CV0）：备选切法列的裁决不进字形库（书文照常落），主切法列不受影响。"""
from __future__ import annotations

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


def _ev(shape="第"):
    return make_event("b", 1, "confirm", EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK,
                                                     page=1, col=1, slot=1), {"v": "confirm", "shape": shape},
                      ts="2026-12-22T00:00:00Z")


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
    assert r.alt_cut == 1 and r.alt_cut_keys == [KEY] and _n(db) == 0
    assert r.to_dict()["alt_cut"] == 1


def test_main_column_not_gated(db, monkeypatch):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "resolve_patch_key", lambda book, key, store=None: key)
    r = glyphdb_admit([(_ev(), None)], db_path=str(db))
    assert r.alt_cut == 0 and r.alt_cut_keys == []


def test_gate_switch_off(db, monkeypatch):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "resolve_patch_key", lambda book, key, store=None: key + "alt")
    monkeypatch.setenv("GUJI_GLYPH_ALT_GATE", "0")
    assert glyphdb_admit([(_ev(), None)], db_path=str(db)).alt_cut == 0
