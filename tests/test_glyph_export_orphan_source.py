"""实例的来源在 sources 表里没有行时，导出不能把 admissions／instances 写成 0 行（text-check --apply 清空 admissions，12-06）。"""
import json

import numpy as np

from guji_manager.ops import glyph_export as GE


def _png():
    import cv2
    ok, buf = cv2.imencode(".png", np.full((32, 32), 200, np.uint8))
    return buf.tobytes()


def test_orphan_source_row_is_added_and_admissions_exported(tmp_path):
    from open_guji_cv.clustering.glyph_db import GlyphDB
    db = GlyphDB(str(tmp_path / "g.db"))
    db.conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES ('book_edition','bk1')")
    db.admit_instance("v2:001:1:1:1", "一", _png(), provenance="human", page="001", col=1, idx=1)
    n_inst = db.conn.execute("SELECT COUNT(*) FROM instances").fetchone()[0]
    assert n_inst == 1
    db.conn.execute("DELETE FROM sources")           # 重建自空 sources.jsonl 的状态
    db.conn.commit()
    assert db.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 0
    out = tmp_path / "store"
    rep = GE.export_store(db, out)
    assert rep["instances"] == n_inst
    row = db.conn.execute("SELECT edition_tag FROM sources WHERE source_id='v2'").fetchone()
    assert row[0] == "bk1"
    assert len((out / "admissions.jsonl").read_text().splitlines()) == 1
