"""AI 判「不对」（kind=confirm、v=not_a_char、level=ai、source=char_review，CV4 12-21 定）不是人裁：
crop_exclude 不进排除名单、glyphdb_admit 不撤库里更早的人裁刻例、gold_add 不落 instances 金标。"""
from __future__ import annotations

import sqlite3

import cv2
import numpy as np
import pytest

import open_guji_cv.steps  # noqa: F401
from open_guji_cv.clustering.glyph_db import GlyphDB
from open_guji_cv.feedback.events import EventTarget
from guji_manager.feedback.consumers import crop_exclude, glyphdb_admit, gold_add, is_ai_negative

from helpers import make_event_h as make_event

BOOK = "abook"
KEY = f"{BOOK}:1:1:1"
AI = {"level": "ai", "by": "claude-x", "channel": "llm", "source": "char_review", "shape": "二"}


def _ev(payload, ts="2026-10-25T00:00:00Z", batch="b", kind="confirm"):
    return make_event(batch, 1, kind, EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK,
                                                  page=1, col=1, slot=1), payload, ts=ts)


def _png() -> bytes:
    img = np.full((80, 80), 255, np.uint8)
    cv2.rectangle(img, (6, 10), (70, 70), 0, 4)
    return cv2.imencode(".png", img)[1].tobytes()


@pytest.mark.parametrize("v", ["not_a_char", "damaged", "figure"])
def test_is_ai_negative(v):
    assert is_ai_negative(_ev({"v": v, **AI}))
    assert not is_ai_negative(_ev({"v": v}))                       # 人裁（夹具补 level=human）
    assert not is_ai_negative(_ev({"v": "confirm", **AI}))        # AI 有字裁定不在此列


@pytest.mark.parametrize("v", ["not_a_char", "damaged", "figure"])
def test_crop_exclude_skips_ai(tmp_path, v):
    lst = tmp_path / "x.jsonl"
    r = crop_exclude([(_ev({"v": v, **AI}), None)], list_path=str(lst))
    assert r.added == 0 and not lst.exists()
    r = crop_exclude([(_ev({"v": v}), None)], list_path=str(lst))
    assert r.added == 1                                            # 人裁照旧


def test_glyphdb_admit_ai_not_a_char_does_not_withdraw(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    p = tmp_path / "g.db"
    g = GlyphDB(p)
    assert g.admit_instance(f"v2:{KEY}", "之", _png(), provenance="human", page="1", col=1, idx=1)
    g.conn.commit()
    g.close()
    glyphdb_admit([(_ev({"v": "not_a_char", **AI}, "2026-10-26T00:00:00Z"), None)], db_path=str(p))
    c = sqlite3.connect(p)
    assert c.execute("SELECT char FROM admissions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()
    c.close()


def test_gold_add_skips_ai_negative():
    class S:
        def add(self, *a, **k):
            raise AssertionError("不该落金标")
    r = gold_add([(_ev({"v": "not_a_char", **AI}), None)], store=S(), dry_run=True)
    assert r.skipped == 1 and r.added == 0
