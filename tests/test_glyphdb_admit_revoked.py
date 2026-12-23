"""已撤样本不被自动入库步重新收进来（GM4 12-23，脉经 2:64:3:18a「千」）：
库里该格 provenance=human_revoked_<日期> 时，事件重放不能把它当『机器刻例升人裁』撤了重进；
只有晚于撤销日的人裁才可能重进。另：事件 target 缺 page／col／slot（会员票只带格键）时，页列位从格键取，不写空页 col 0 idx 0。"""
from __future__ import annotations

import sqlite3

import cv2
import numpy as np
import pytest

import open_guji_cv.steps  # noqa: F401
from open_guji_cv.clustering.glyph_db import GlyphDB
from open_guji_cv.feedback.events import EventTarget
from guji_manager.feedback.consumers import glyphdb_admit

from helpers import make_event_h as make_event

BOOK = "abook"
KEY = f"{BOOK}:64:3:18"


def _png() -> bytes:
    img = np.full((80, 80), 255, np.uint8)
    cv2.rectangle(img, (6, 10), (70, 70), 0, 4)
    return cv2.imencode(".png", img)[1].tobytes()


def _ev(ts, target_full=True, shape="千"):
    t = EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK, page=64, col=3, slot=18) if target_full \
        else EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK)
    return make_event("c8-own-vote", 1, "confirm", t, {"v": "confirm", "shape": shape, "level": "human", "by": "someone"}, ts=ts)


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    p = tmp_path / "g.db"
    g = GlyphDB(p)
    g.set_book_edition(BOOK)
    g.conn.commit()
    g.close()
    return p


def _seed_revoked(p, day="20261223"):
    g = GlyphDB(p)
    assert g.admit_instance(f"v2:{KEY}", "千", _png(), provenance=f"human_revoked_{day}", page="64", col=3, idx=18, edition_tag="b")
    g.conn.commit()
    g.close()


def _prov(p):
    c = sqlite3.connect(p)
    try:
        r = c.execute("SELECT provenance FROM admissions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def test_old_human_event_does_not_readmit_revoked(lib):
    _seed_revoked(lib)
    r = glyphdb_admit([(_ev("2026-12-11T00:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human_revoked_20261223"
    assert r.added == 0


def test_next_day_event_may_readmit(lib):
    _seed_revoked(lib)
    glyphdb_admit([(_ev("2026-12-24T00:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human"


def _evict_at(p, at):
    c = sqlite3.connect(p)
    c.execute("INSERT INTO evictions(instance_id, char, reason, at) VALUES(?,?,?,?)", (f"v2:{KEY}", "千", "只退样本 t", at))
    c.commit()
    c.close()


def test_same_day_event_after_revoke_moment_readmits(lib):          # 同日先撤后裁：放行
    _seed_revoked(lib)
    _evict_at(lib, "2026-12-23T05:37:51+00:00")
    r = glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human" and not r.revoked_hold


def test_same_day_event_before_revoke_moment_blocked(lib):          # 同日先裁后撤：挡住
    _seed_revoked(lib)
    _evict_at(lib, "2026-12-23T05:37:51+00:00")
    glyphdb_admit([(_ev("2026-12-23T01:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human_revoked_20261223"


def test_same_day_without_revoke_moment_is_held_and_listed(lib):    # 取不到撤销时刻：不入也不丢，列清单
    _seed_revoked(lib)
    r = glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human_revoked_20261223" and len(r.revoked_hold) == 1


def test_key_only_target_gets_page_col_idx_from_key(lib):
    g = GlyphDB(lib)
    assert g.admit_instance(f"v2:{KEY}", "千", _png(), provenance="auto", page="64", col=3, idx=18, edition_tag="b")
    g.conn.commit()
    g.close()
    glyphdb_admit([(_ev("2026-12-24T00:00:00Z", target_full=False), None)], db_path=str(lib))
    c = sqlite3.connect(lib)
    r = c.execute("SELECT page, col, idx FROM instances WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()
    c.close()
    assert r and str(r[0]) == "64" and r[1] == 3 and r[2] == 18


def test_backfilled_ballot_after_retire_moment_readmits(lib):
    """脉经 2:64:3:18a「千」实情（CV0 12-23）：05:37:51 只退样本，本人 05:50:16 点的票经补记行（bf:<票号>）入库——撤后的新人裁，放行。"""
    _seed_revoked(lib)
    _evict_at(lib, "2026-12-23T05:37:51+00:00")
    e = _ev("2026-12-23T05:50:16Z").model_copy(update={"id": "bf:cr:i:abook:pi_x:V~1"})
    r = glyphdb_admit([(e, None)], db_path=str(lib))
    assert r.added == 1 and _prov(lib) == "human" and not r.revoked_hold


def test_readmit_leaves_no_extra_empty_eviction(lib):               # 重入不多写「字空、原因空」撤例行（12-23 脉经千）
    _seed_revoked(lib)
    _evict_at(lib, "2026-12-23T05:37:51+00:00")
    glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    c = sqlite3.connect(lib)
    rows = c.execute("SELECT char, reason, at FROM evictions WHERE instance_id=?", (f"v2:{KEY}",)).fetchall()
    c.close()
    assert rows == [("千", "只退样本 t", "2026-12-23T05:37:51+00:00")] and _prov(lib) == "human"


def test_readmit_diff_char_old_row_leaves_no_empty_eviction(lib):   # 已撤旧行字形不同（stale 分支）也不留空撤例行
    g = GlyphDB(lib)
    assert g.admit_instance(f"v2:{KEY}", "干", _png(), provenance="human_revoked_20261223", page="64", col=3, idx=18, edition_tag="b")
    g.conn.commit(); g.close()
    _evict_at(lib, "2026-12-23T05:37:51+00:00")
    glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    c = sqlite3.connect(lib)
    rows = c.execute("SELECT char, reason, at FROM evictions WHERE instance_id=?", (f"v2:{KEY}",)).fetchall()
    c.close()
    assert all(r[0] for r in rows) and _prov(lib) == "human"


def test_readmit_revoked_without_exemplar_leaves_no_empty_eviction(lib):   # 千的真实形态：已撤样本只剩 admissions 行、没有刻例
    _seed_revoked(lib)
    _evict_at(lib, "2026-12-23T05:37:51+00:00")
    c = sqlite3.connect(lib); c.execute("DELETE FROM exemplars WHERE instance_id=?", (f"v2:{KEY}",)); c.commit(); c.close()
    glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    c = sqlite3.connect(lib)
    rows = c.execute("SELECT char, reason, at FROM evictions WHERE instance_id=?", (f"v2:{KEY}",)).fetchall()
    c.close()
    assert rows == [("千", "只退样本 t", "2026-12-23T05:37:51+00:00")] and _prov(lib) == "human"


def _ev_row(p, char, reason, at):
    c = sqlite3.connect(p)
    c.execute("INSERT INTO evictions(instance_id, char, reason, at) VALUES(?,?,?,?)", (f"v2:{KEY}", char, reason, at))
    c.commit(); c.close()


def _seed_old_auto(p):
    g = GlyphDB(p)
    assert g.admit_instance(f"v2:{KEY}", "千", _png(), provenance="auto", page="64", col=3, idx=18, edition_tag="b")
    g.conn.commit(); g.close()
    c = sqlite3.connect(p)
    c.execute("UPDATE admissions SET admitted_at='2026-01-01T00:00:00+00:00' WHERE instance_id=?", (f"v2:{KEY}",))
    c.commit(); c.close()


def test_eviction_only_blocks_older_event_and_passes_newer(lib):    # 只有撤例行（无 revoked 来路、入库早于撤例）
    _seed_old_auto(lib)
    _ev_row(lib, "千", "只退样本 t", "2026-12-23T05:37:51+00:00")
    glyphdb_admit([(_ev("2026-12-23T01:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "auto"
    glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human"


def test_empty_eviction_row_does_not_block(lib):                    # 字空且原因空的撤例行不算撤销
    _seed_old_auto(lib)
    _ev_row(lib, None, None, "2026-12-23T09:00:00+00:00")
    glyphdb_admit([(_ev("2026-12-23T08:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human"


def test_same_second_admission_counts_in_library(lib):              # 入库时刻不早于撤例时刻＝在库，不挡
    g = GlyphDB(lib)
    assert g.admit_instance(f"v2:{KEY}", "千", _png(), provenance="auto", page="64", col=3, idx=18, edition_tag="b")
    g.conn.commit(); g.close()
    c = sqlite3.connect(lib)
    at = c.execute("SELECT admitted_at FROM admissions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()[0]
    c.close()
    _ev_row(lib, "千", "只退样本 t", at)
    glyphdb_admit([(_ev("2026-12-23T00:00:00Z"), None)], db_path=str(lib))
    assert _prov(lib) == "human"
