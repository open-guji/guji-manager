"""只改 admissions.evidence（如补 level）时导出指纹也要变，否则 db push --with-glyph 判「没变」不导出（GM2 12-23）。"""
import sqlite3

from guji_manager.datastore.workcopy import fp_same
from guji_manager.ops.central_glyph import _export_signature_v1, export_signature


def _db(tmp_path):
    from open_guji_cv.clustering.glyph_db import GlyphDB
    p = tmp_path / "g.db"
    GlyphDB(p).close()
    c = sqlite3.connect(p)
    c.execute("INSERT INTO admissions (instance_id, char, provenance, evidence, admitted_at) VALUES ('v2:a','天','human','{}','t')")
    c.commit()
    c.close()
    return p


def test_signature_changes_when_only_evidence_changes(tmp_path):
    p = _db(tmp_path)
    before = export_signature(p)
    c = sqlite3.connect(p)
    c.execute("UPDATE admissions SET evidence='{\"level\": \"human\"}' WHERE instance_id='v2:a'")
    c.commit()
    c.close()
    after = export_signature(p)
    assert before != after
    assert before.split(":")[0] == after.split(":")[0] == _export_signature_v1(p)     # v1 部分（旧指纹）没变


def test_fp_same_accepts_legacy_state_value(tmp_path):
    p = _db(tmp_path)
    new = export_signature(p)
    assert fp_same(new, _export_signature_v1(p))        # 旧状态里记的是 v1：库没动就算没变，不整库导出
    assert fp_same(new, new)
    assert not fp_same(new, "x" * 64)
    assert not fp_same(new, None)
