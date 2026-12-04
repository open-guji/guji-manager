"""evict 之后有 admit 的算在库（CV0 12-04）。"""
import sqlite3

from guji_manager.ops.glyph_evicted import evicted_now, evicted_now_db


def test_evicted_now_rules():
    ev = [{"instance_id": "a", "at": "2026-12-01T00:00:00"},                       # 撤了没回
          {"instance_id": "b", "at": "2026-12-01T00:00:00"},                       # 撤后又进
          {"instance_id": "c", "at": "2026-12-01T00:00:00", "restored": True},     # 原样补回带标记
          {"instance_id": "d", "at": "2026-12-01T00:00:00", "reason": "x; restored 12-04"},
          {"instance_id": "e", "at": "2026-11-01T00:00:00"},                       # 进→撤→进→再撤
          {"instance_id": "e", "at": "2026-12-03T00:00:00"}]
    ad = [{"instance_id": "b", "admitted_at": "2026-12-02T00:00:00"},
          {"instance_id": "c", "admitted_at": "2026-10-01T00:00:00"},
          {"instance_id": "e", "admitted_at": "2026-11-15T00:00:00"},
          {"instance_id": "z", "admitted_at": "2026-12-02T00:00:00"}]
    assert evicted_now(ev, ad) == {"a", "e"}
    assert evicted_now([], ad) == set()


def test_evicted_now_db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT)")
    c.execute("CREATE TABLE admissions (instance_id TEXT, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT)")
    c.executemany("INSERT INTO evictions VALUES (?,?,?,?)",
                  [("a", "甲", "ai-audit", "2026-12-01"), ("b", "乙", "ai-audit", "2026-12-01")])
    c.execute("INSERT INTO admissions VALUES ('b','乙','human','{}','2026-12-04')")
    assert evicted_now_db(c) == {"a"}
