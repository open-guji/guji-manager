"""字形库入库按事件 level 写来源（CV3 12-22）：level=human→provenance=human；level=ai→auto 且 evidence 记 level；
没有 level 且批次表也认不出的事件不进库（不当人裁）；批次表认成 human 的单列计 no_level；AI 级不覆盖库里已有的人裁刻例。
根因：脉经 v2:6:40:9:14（图是十）被 MJ 的 AI 看图事件标成「干」，进库却被记成 human。"""
from __future__ import annotations

import json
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
KEY = f"{BOOK}:1:1:1"


def _png() -> bytes:
    img = np.full((80, 80), 255, np.uint8)
    cv2.rectangle(img, (6, 10), (70, 70), 0, 4)
    return cv2.imencode(".png", img)[1].tobytes()


def _ev(payload, ts="2026-12-22T00:00:00Z", batch="b"):
    return make_event(batch, 1, "confirm", EventTarget(step="seed_admit", unit="cell", key=KEY, book=BOOK,
                                                       page=1, col=1, slot=1), {"v": "confirm", **payload}, ts=ts)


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


def _row(p):
    c = sqlite3.connect(p)
    try:
        r = c.execute("SELECT char, provenance, evidence FROM admissions WHERE instance_id=?", (f"v2:{KEY}",)).fetchone()
        return (r[0], r[1], json.loads(r[2] or 'null') or {}) if r else None
    finally:
        c.close()


def _seed(p, char="之", prov="human"):
    g = GlyphDB(p)
    assert g.admit_instance(f"v2:{KEY}", char, _png(), provenance=prov, page="1", col=1, idx=1, edition_tag="b")
    g.conn.commit()
    g.close()


def test_human_level_admits_as_human(lib):
    _seed(lib, "之", "auto")
    glyphdb_admit([(_ev({"shape": "十", "level": "human", "by": "someone@x.org"}), None)], db_path=str(lib))
    r = _row(lib)
    assert r and r[0] == "十" and r[1] == "human" and r[2]["level"] == "human"


def test_ai_level_admits_as_auto_with_level(lib):
    _seed(lib, "之", "auto")
    glyphdb_admit([(_ev({"shape": "十", "level": "ai", "by": "claude-mj", "channel": "llm", "ref": "十"}, batch="V-mj-img-x"), None)],
                  db_path=str(lib))
    r = _row(lib)
    assert r and r[0] == "十" and r[1] == "auto" and r[2]["level"] == "ai" and r[2]["batch"] == "V-mj-img-x"


def test_no_level_not_admitted(lib):
    e = _ev({"shape": "十"})
    e.payload.pop("level", None)
    glyphdb_admit([(e, None)], db_path=str(lib))
    assert _row(lib) is None


def test_ai_does_not_override_human(lib):
    _seed(lib, "十", "human")
    r = glyphdb_admit([(_ev({"shape": "干", "level": "ai", "by": "claude-mj", "channel": "llm"},
                            ts="2026-12-23T00:00:00Z"), None)], db_path=str(lib))
    row = _row(lib)
    assert row[0] == "十" and row[1] == "human" and r.skipped >= 1 and r.ai_skip_human == 1 and r.ai_auto == 0


def test_ai_replaces_auto_and_counts(lib):
    _seed(lib, "之", "auto")
    r = glyphdb_admit([(_ev({"shape": "十", "level": "ai", "by": "claude-mj", "channel": "llm", "machine": "十"}), None)], db_path=str(lib))
    assert _row(lib)[:2] == ("十", "auto") and r.ai_auto == 1


def test_unknown_source_stays_human(lib):
    """会员票、`user`、来源不明（level=human，by 不是 AI 名）仍按人裁，不降成 auto。"""
    for by in ("member:FAKEMAAJ", "user", "local-dev@127.0.0.1"):
        _seed(lib, "之", "auto") if _row(lib) is None else None
        glyphdb_admit([(_ev({"shape": "十", "level": "human", "by": by}), None)], db_path=str(lib))
        assert _row(lib)[1] == "human"


def test_replay_idempotent(lib):
    ev = _ev({"shape": "十", "level": "ai", "by": "claude-mj", "channel": "llm"})
    glyphdb_admit([(ev, None)], db_path=str(lib))
    first = _row(lib)
    glyphdb_admit([(ev, None)], db_path=str(lib))
    assert _row(lib) == first


def test_human_overrides_ai(lib):
    _seed(lib, "干", "auto")
    glyphdb_admit([(_ev({"shape": "十", "level": "human", "by": "someone@x.org"}, ts="2026-12-23T00:00:00Z"), None)],
                  db_path=str(lib))
    row = _row(lib)
    assert row[0] == "十" and row[1] == "human"


def test_ai_variant_char_goes_to_pool_not_library(lib, monkeypatch):
    """同义异体字只有 AI 看图、没人裁：不入刻例（待核池）；人裁照旧入；开关 GUJI_AI_VARIANT_POOL=0 恢复旧行为。"""
    _seed(lib, "之", "auto")
    r = glyphdb_admit([(_ev({"shape": "為", "level": "ai", "by": "claude-mj", "channel": "llm"}, batch="V-mj-img-x"), None)],
                      db_path=str(lib))
    assert r.variant_pool == 1 and _row(lib)[0] == "之"            # 库里仍是旧字，没被 AI 的「為」改
    glyphdb_admit([(_ev({"shape": "為", "level": "human", "by": "someone@x.org"}, ts="2026-12-22T01:00:00Z"), None)], db_path=str(lib))
    assert _row(lib)[0] == "為" and _row(lib)[1] == "human"
    monkeypatch.setenv("GUJI_AI_VARIANT_POOL", "0")


@pytest.mark.parametrize("pl,ok,basis", [
    ({"basis": "vision"}, False, None), ({}, False, None), ({"basis": "carved_form", "ref": "木"}, False, None),
    ({"ref": "十"}, True, "整理本同字"), ({"machine": "十"}, True, "机器首选同字"),
    ({"basis": "glyph_wenyi"}, True, "文意"), ({"machine": "十", "cand": "干"}, True, "机器首选同字")])
def test_ai_vision_only_not_admitted(lib, pl, ok, basis):
    """CV0 12-24 21:53Z（用户 13:44 答「AI 只看图不算放行依据」）：level=ai 且没有文意／整理本同字／机器首选同字依据的，不入刻例；有依据的记 ai_basis。"""
    _seed(lib, "之", "auto")
    r = glyphdb_admit([(_ev({"shape": "十", "level": "ai", "by": "claude-mj", "channel": "llm", **pl}), None)], db_path=str(lib))
    row = _row(lib)
    assert bool(row and row[0] == "十") == ok
    if ok:
        assert row[2]["ai_basis"] == basis
    else:
        assert r.ai_vision_pool == 1 and r.ai_auto == 0


def test_ai_evidence_agrees_with_vision_only_unbacked():
    """入库的「只看图」与 ai_hold.vision_only_unbacked 共用 vision_only_basis 表：表里的 basis，两边对「有没有整理本同字」判得一致。"""
    from guji_manager.ai_evidence import ai_evidence
    from guji_manager.ai_hold import vision_only_basis, vision_only_unbacked
    for b in sorted(vision_only_basis()):
        # 落字闸现在只看 payload.basis_class（CV0 12-24 22:50Z），整理本字由闸对包再核：带 basis_class＝整理本同字且包里 ref 一致才算有依据
        assert vision_only_unbacked(b, "十", "十", basis_class="整理本同字") is False and ai_evidence({"basis": b, "ref": "十", "basis_class": "整理本同字"}, "十") == "整理本同字"
        assert vision_only_unbacked(b, "十", "干", basis_class="整理本同字") is True and ai_evidence({"basis": b, "ref": "干", "basis_class": "整理本同字"}, "十") is None
        assert vision_only_unbacked(b, "十", "十") is True          # 没有 basis_class：落字闸不认（入库侧仍认载荷 ref，由 CV3 定要不要同步）


def test_variant_classifier_never_exemplar(lib):
    """异体分类器通道（basis=variant_classifier、level=ai）可以放行书文，但自己放的格不进刻例：即使 ref／machine 同字也不收。"""
    _seed(lib, "之", "auto")
    r = glyphdb_admit([(_ev({"shape": "十", "level": "ai", "by": "classifier", "channel": "llm", "basis": "variant_classifier",
                             "ref": "十", "machine": "十"}), None)], db_path=str(lib))
    row = _row(lib)
    assert not (row and row[0] == "十") and r.ai_vision_pool == 1 and r.ai_auto == 0
