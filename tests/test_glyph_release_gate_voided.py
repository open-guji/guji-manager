"""出库闸：来源事件已作废的人裁入库不算人裁（缺省不排除，老行为；GM2 12-25，CV0）。"""
import json
from guji_manager.ops import glyph_release_gate as G


def _mk(tmp_path):
    from open_guji_cv.clustering.glyph_db import GlyphDB
    import numpy as np
    from PIL import Image
    import io
    def png(v):
        b = io.BytesIO(); Image.fromarray((np.ones((8, 8), "uint8") * v)).save(b, "PNG"); return b.getvalue()
    db = GlyphDB(tmp_path / "g.db")
    db.set_book_edition("b")
    db.admit_instance("v2:1:1:1:1", "甲", png(10), provenance="human", evidence={"event": "evt_void"})
    db.admit_instance("v2:1:1:1:2", "乙", png(10), provenance="human", evidence={"event": "evt_ok"})   # 同图不同字：人裁×人裁冲突
    db.close()
    return tmp_path / "g.db"


def test_voided_event_excluded_from_dup_check(tmp_path):
    db = _mk(tmp_path)
    assert G.check(db)["human_dup"]["n"] == 1                       # 缺省：照拦
    assert G.check(db, frozenset({"evt_void"}))["human_dup"]["n"] == 0
    assert G.check(db, frozenset({"evt_other"}))["human_dup"]["n"] == 1


def test_voided_events_from_central_pages():
    rows = [[1, "e1"], [2, "e2"]]
    q = lambda sql, p: rows if p[1] == 0 else []
    assert G.voided_events_from_central("ws", q) == {"e1", "e2"}
