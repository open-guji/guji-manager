"""字形库人裁以最后一票为准（`glyphdb_admit`，sheldon 2026-10-26）。

此前库按消费顺序覆盖：补消费积压时更早的票后消费，把新票压掉（vol04:143:9:16 改判 由 后又被 10-22 的 山 盖回）；
后来判切坏／非字的格，库里更早的人裁刻例也一直留着。"""
from __future__ import annotations
from guji_manager import waive as _waive

import sqlite3

import cv2
import numpy as np
import pytest

import open_guji_cv.steps  # noqa: F401
from open_guji_cv.clustering.glyph_db import GlyphDB
from guji_manager.feedback.consumers import glyphdb_admit
from open_guji_cv.feedback.events import EventTarget, make_event

from helpers import make_event_h as make_event   # 12-11 去读口兜底：人裁夹具补 level（cv tests/helpers.py）

BOOK = "abook"
KEY = f"{BOOK}:1:1:1"


def _png() -> bytes:
    img = np.full((80, 80), 255, np.uint8)
    cv2.rectangle(img, (6, 10), (70, 70), 0, 4)
    return cv2.imencode(".png", img)[1].tobytes()


def _ev(payload: dict, ts: str, batch: str, kind: str = "confirm"):
    return make_event(batch, 1, kind, EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK,
                                                  page=1, col=1, slot=1), payload, ts=ts)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    p = tmp_path / "g.db"
    g = GlyphDB(p)
    assert g.admit_instance(f"v2:{KEY}", "之", _png(), provenance="human", page="1", col=1, idx=1)
    g.conn.commit()
    g.close()
    return p


def _lib(p) -> str | None:
    c = sqlite3.connect(p)
    try:
        r = c.execute("SELECT char FROM admissions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def test_older_vote_consumed_later_does_not_override(db):
    new = _ev({"v": "confirm", "shape": "由"}, "2026-10-24T18:15:12Z", "new")
    old = _ev({"v": "confirm", "shape": "山"}, "2026-10-22T19:04:54Z", "old")
    glyphdb_admit([(new, None)], db_path=str(db))
    assert _lib(db) == "由"
    r = glyphdb_admit([(old, None)], db_path=str(db))
    assert _lib(db) == "由" and r.superseded == 1


def test_same_batch_out_of_order_takes_latest(db):
    new = _ev({"v": "confirm", "shape": "由"}, "2026-10-24T18:15:12Z", "new")
    old = _ev({"v": "confirm", "shape": "山"}, "2026-10-22T19:04:54Z", "old")
    glyphdb_admit([(new, None), (old, None)], db_path=str(db))
    assert _lib(db) == "由"


def test_later_seg_defect_or_not_a_char_withdraws(db):
    glyphdb_admit([(_ev({"v": "confirm", "shape": "由"}, "2026-10-24T00:00:00Z", "a"), None)], db_path=str(db))
    r = glyphdb_admit([(_ev({"v": "seg_defect"}, "2026-10-25T00:00:00Z", "b"), None)], db_path=str(db))
    assert _lib(db) is None and r.withdrawn == 1


def test_not_a_char_withdraws_and_older_one_does_not(db):
    glyphdb_admit([(_ev({"v": "confirm", "shape": "由"}, "2026-10-24T00:00:00Z", "a"), None)], db_path=str(db))
    r = glyphdb_admit([(_ev({}, "2026-10-01T00:00:00Z", "old", kind="not_a_char"), None)], db_path=str(db))
    assert _lib(db) == "由" and r.superseded == 1
    glyphdb_admit([(_ev({}, "2026-10-25T00:00:00Z", "new", kind="not_a_char"), None)], db_path=str(db))
    assert _lib(db) is None


def test_legacy_admission_without_event_time_still_overridden(db):
    # 库里刻例证据没有事件（老数据）：照老规矩，后消费的覆盖
    glyphdb_admit([(_ev({"v": "confirm", "shape": "山"}, "2026-09-01T00:00:00Z", "x"), None)], db_path=str(db))
    assert _lib(db) == "山"


def test_confirm_event_with_v_not_a_char_withdraws(db):
    glyphdb_admit([(_ev({"v": "confirm", "shape": "奉"}, "2026-10-01T00:00:00Z", "a"), None)], db_path=str(db))
    glyphdb_admit([(_ev({"v": "not_a_char"}, "2026-10-02T00:00:00Z", "b"), None)], db_path=str(db))
    assert _lib(db) is None


def test_relabel_evicts_machine_seeded_exemplar_without_admission(db):
    """机器播种的刻例没有 admissions 行：人裁改判成别的字时，旧字头下的刻例也要撤（史記 70 例 史／經 并列，2026-11-03）。"""
    c = sqlite3.connect(db)
    c.execute("DELETE FROM admissions WHERE instance_id=?", (f"v2:{KEY}",))
    c.commit()
    c.close()
    glyphdb_admit([(_ev({"v": "confirm", "shape": "由"}, "2026-10-31T00:00:00Z", "a"), None)], db_path=str(db))
    c = sqlite3.connect(db)
    try:
        rows = c.execute("SELECT g.char FROM exemplars e JOIN glyphs g USING(glyph_id) WHERE e.instance_id=?",
                         (f"v2:{KEY}",)).fetchall()
        assert rows == [("由",)]
        assert c.execute("SELECT count(*) FROM glyphs WHERE char='之'").fetchone()[0] == 0
    finally:
        c.close()


def _prov(p) -> str | None:
    c = sqlite3.connect(p)
    try:
        r = c.execute("SELECT provenance FROM admissions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def _counts(p) -> tuple[int, int]:
    c = sqlite3.connect(p)
    try:
        return (c.execute("SELECT count(*) FROM exemplars WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()[0],
                c.execute("SELECT count(*) FROM evictions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()[0])
    finally:
        c.close()


@pytest.fixture
def auto_db(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    p = tmp_path / "a.db"
    g = GlyphDB(p)
    assert g.admit_instance(f"v2:{KEY}", "之", _png(), provenance="auto", page="1", col=1, idx=1)
    g.conn.commit()
    g.close()
    return p


def test_same_char_auto_upgrades_to_human_without_eviction_row(auto_db):
    assert _prov(auto_db) == "auto"
    r = glyphdb_admit([(_ev({"v": "confirm", "shape": "之"}, "2026-11-09T00:00:00Z", "up"), None)],
                      db_path=str(auto_db))
    assert _prov(auto_db) == "human" and _lib(auto_db) == "之"
    assert _counts(auto_db) == (1, 0)
    assert r.updated == 1 and r.added == 1 and r.skipped == 0


def test_same_char_human_stays_idempotent(db):
    r = glyphdb_admit([(_ev({"v": "confirm", "shape": "之"}, "2026-11-09T00:00:00Z", "again"), None)],
                      db_path=str(db))
    assert _prov(db) == "human" and _counts(db) == (1, 0)
    assert r.skipped == 1 and r.updated == 0


def test_different_char_auto_still_evicts_and_admits(auto_db):
    r = glyphdb_admit([(_ev({"v": "confirm", "shape": "由"}, "2026-11-09T00:00:00Z", "diff"), None)],
                      db_path=str(auto_db))
    assert _prov(auto_db) == "human" and _lib(auto_db) == "由" and r.updated == 1


def test_no_products_refuses_original_key(db, monkeypatch):
    """本机没有这页现行切分产物（只有字块缓存）：不按原键取图（史記 11-26 回库贴错图），计 no_products。"""
    _waive.revoke(monkeypatch, "admit_no_products_ok")
    e = _ev({"v": "confirm", "shape": "由"}, "2026-10-24T18:15:12Z", "new")
    r = glyphdb_admit([(e, None)], db_path=str(db), bindings_of=lambda b, p: None)
    assert r.no_products == 1 and r.added == 0 and not r.errors
    assert r.retry_ids == [e.id]   # 没入库的不能记已消费
    assert _lib(db) == "之"
    # 查到了页、只是没有这条事件的行：照旧按原键（缓存在不在另说，不贴错图的前提是页有产物）
    r2 = glyphdb_admit([(e, None)], db_path=str(db), bindings_of=lambda b, p: {})
    assert r2.no_products == 0


def test_route_does_not_mark_no_products_consumed(db, monkeypatch, tmp_path):
    """events route：本机无产物（no_products）的 glyphdb_admit 事件不记已消费，换机器还能再消费（12-08 空消费修复）。"""
    from open_guji_cv.feedback.events import EventLog
    from guji_manager.feedback.consumers import route_and_consume
    from guji_manager.feedback.routes import Destination, Route, RouteTable
    _waive.revoke(monkeypatch, "admit_no_products_ok")
    root = tmp_path / "fb"
    log = EventLog(root)
    e = _ev({"v": "confirm", "shape": "由"}, "2026-10-24T18:15:12Z", "new")
    log.append([e])
    table = RouteTable([Route(match={"kind": "confirm"}, to=[Destination(consumer="glyphdb_admit")])])
    out = route_and_consume(log, table=table, db_path=str(db), bindings_of=lambda b, p: None)
    assert out["results"][0]["no_products"] == 1
    assert e.id not in log.consumed_ids("glyphdb_admit")
    # 有产物（绑定查得到页）后再消费就能入库并记账
    route_and_consume(log, table=table, db_path=str(db), bindings_of=lambda b, p: {})
