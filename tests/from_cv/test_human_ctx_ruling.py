"""人判的文意裁定当人裁（2026-12-01 CV0／CV3）：快审页点选、形近字线人看图核两类裁定记成了 model。

- `guji ctx-ruling write --human-by`：actor=user、payload.level=human、by（同 cv #2412）；
- glyph_audit 撤例／改标：这格有人判文意裁定 → 当人裁来路，写作废标记（推库红线闸因此拦下）；模型裁定照旧不算；
- keep-human 也放这些格走。
"""
from __future__ import annotations

import json

import cv2
import numpy as np
import pytest
from open_guji_cv.clustering.glyph_db import GlyphDB
from open_guji_cv.feedback.events import EventTarget, make_event
from open_guji_cv.feedback.rulings import RulingLog

from guji_manager import ctx_ruling as CR
from guji_manager.feedback.glyph_audit import glyph_audit, is_human_ctx_ruling
from guji_manager.ops import keep_human as KH


def _png(k=0):
    img = np.full((64, 64), 255, np.uint8)
    cv2.rectangle(img, (10 + k, 10), (50, 50 - k), 0, 3)
    return cv2.imencode(".png", img)[1].tobytes()


def _ruling(seq, key, char, *, model, actor="model", level=None):
    p = {"source": "llm", "group": "O", "char": char, "model": model, "cell": key, "conf": "high"}
    if level:
        p["level"] = level
    return make_event("llm-ctx-t", seq, "ctx_ruling",
                      EventTarget(step="seed_admit", unit="cell", key=key, book=key.split(":")[0]), p, actor=actor,
                      ts=f"2026-11-26T00:00:{seq:02d}Z")


def _setup(tmp_path, monkeypatch, admits, rulings):
    db_path = tmp_path / "output" / "glyph.db"
    db_path.parent.mkdir()
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("GUJI_GLYPH_DB", str(db_path))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    g = GlyphDB(db_path)
    for iid, ch, prov in admits:
        g.admit_instance(iid, ch, _png(), provenance=prov, page="1", col=1, idx=1)
    g.close()
    RulingLog(tmp_path / "feedback").append(rulings, validate=False)
    return db_path


def _stale(tmp_path):
    p = tmp_path / "feedback" / "lists" / "stale_verdicts.tsv"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _evict(db_path, iid, seq=1):
    ev = make_event("ga", seq, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key=iid),
                    {"v": "evict", "instance_id": iid})
    return glyph_audit([(ev, None)], db_path=str(db_path))


@pytest.mark.parametrize("kw", [
    {"model": "user-quick-page"},
    {"model": "人看图核(形近字线)"},
    {"model": "user-quick-page", "actor": "user", "level": "human"},      # 回填后／新写的样子
])
def test_evict_cell_with_human_ctx_ruling_voids(tmp_path, monkeypatch, kw):
    db = _setup(tmp_path, monkeypatch, [("v2:21:198:8:11", "宫", "auto")], [_ruling(1, "21:198:8:11", "宫", **kw)])
    r = _evict(db, "v2:21:198:8:11")
    assert not r.errors
    assert _stale(tmp_path).startswith("21:198:8:11\t")      # 当人裁作废 → 推库红线闸拦下要用户点头


def test_model_ctx_ruling_not_human(tmp_path, monkeypatch):
    db = _setup(tmp_path, monkeypatch, [("v2:21:198:8:11", "宫", "auto")],
                [_ruling(1, "21:198:8:11", "宫", model="claude-session")])
    assert not _evict(db, "v2:21:198:8:11").errors
    assert _stale(tmp_path) == ""


def test_is_human_ctx_ruling():
    assert is_human_ctx_ruling(_ruling(1, "1:1:1:1", "甲", model="user-quick-page"))
    assert is_human_ctx_ruling(_ruling(1, "1:1:1:1", "甲", model="x", actor="user"))
    assert not is_human_ctx_ruling(_ruling(1, "1:1:1:1", "甲", model="claude-session"))


def test_keep_human_accepts_ctx_human_cell(tmp_path, monkeypatch):
    db = _setup(tmp_path, monkeypatch, [("v2:5:88:7:12", "滏", "auto"), ("v2:5:88:7:13", "甲", "auto")],
                [_ruling(1, "5:88:7:12", "滏", model="人看图核(形近字线)")])
    g = GlyphDB(db)
    try:
        rows = KH.plan([{"v": "relabel", "instance_id": "v2:5:88:7:12", "char": "釜"},
                        {"v": "relabel", "instance_id": "v2:5:88:7:13", "char": "乙"}], g)
    finally:
        g.close()
    assert rows[0]["ok"], rows[0]
    assert not rows[1]["ok"] and "不是人裁来路" in rows[1]["why"]


def test_build_events_human_by():
    win = {"1:1:1:2": ("甲", "丙", "曰")}
    rows = [{"id": "1:1:1:2", "char": "曰", "conf": "high", "why": ""}]
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="user-quick-page", human_by="Sheldon")
    e = evs[0]
    assert e.actor == "user" and e.reviewer == "Sheldon"
    assert e.payload["level"] == "human" and e.payload["by"] == "Sheldon" and e.payload["model"] == "user-quick-page"
    evs, _ = CR.build_events(rows, win, batch="b", subclass="P", model="m")
    assert evs[0].actor == "model" and evs[0].payload["level"] == "ai" and evs[0].payload["by"] == "m"   # 12-01 起模型判明写 ai（cv #2461）
    with pytest.raises(SystemExit):
        CR.build_events(rows, win, batch="b", subclass="P", model="m", human_by="claude-session")


def test_keep_human_relabel_ctx_human_cell_no_void(tmp_path, monkeypatch):
    """人判文意裁定的格改标走 keep-human：先写同格人裁 confirm（新字），再改库，不写作废标记。"""
    db = _setup(tmp_path, monkeypatch, [("v2:5:88:7:12", "滏", "auto")],
                [_ruling(1, "5:88:7:12", "滏", model="人看图核(形近字线)")])
    spec = tmp_path / "s.jsonl"
    spec.write_text(json.dumps({"v": "relabel", "instance_id": "v2:5:88:7:12", "char": "釜"}) + "\n", encoding="utf-8")
    rep = KH.run(spec, decided_by="Sheldon", basis="b", apply=True, log=lambda *_: None)
    assert rep["applied"]["errors"] == [], rep
    assert _stale(tmp_path) == ""
    g = GlyphDB(db)
    try:
        assert g.conn.execute("SELECT char FROM admissions WHERE instance_id='v2:5:88:7:12'").fetchone()[0] == "釜"
    finally:
        g.close()


def test_is_human_ctx_ruling_by_batch():
    e = _ruling(1, "1:1:1:1", "望", model="claude-session")
    assert not is_human_ctx_ruling(e)
    e2 = make_event("wang-sheldon-20261127~u", 1, "ctx_ruling",
                    EventTarget(step="seed_admit", unit="cell", key="1:1:1:1", book="1"),
                    {"char": "望", "model": "claude-session"}, actor="model")
    assert is_human_ctx_ruling(e2)
