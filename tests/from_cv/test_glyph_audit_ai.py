# -*- coding: utf-8 -*-
"""AI 级字形库审改入口（`guji glyph-db ai-audit --level ai`，ops/glyph_audit_ai.py，2026-12-04）。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from open_guji_cv.clustering.glyph_db import GlyphDB
from open_guji_cv.feedback.events import EventLog, EventTarget, make_event
from open_guji_cv.feedback.lookup import human_chars

from guji_manager.feedback.glyph_audit import glyph_audit
from guji_manager.ops import glyph_audit_ai as GA
from _helpers.img import rect_png as _png


def _confirm(seq, key, shape, ts):
    bk, pg, col, slot = key.split(":")
    return make_event("b", seq, "confirm",
                      EventTarget(step="char_decide", unit="cell", key=key, book=bk,
                                  page=int(pg), col=int(col), slot=int(slot) if slot.isdigit() else None),
                      {"v": "confirm", "shape": shape, "level": "human", "by": "u@x", "channel": "console"},
                      source_format="server", ts=ts)


def _setup(tmp_path, monkeypatch, admits, confirms):
    db_path = tmp_path / "output" / "glyph.db"
    db_path.parent.mkdir()
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("GUJI_GLYPH_DB", str(db_path))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    g = GlyphDB(db_path)
    for iid, ch, prov, k in admits:
        g.admit_instance(iid, ch, _png(k), provenance=prov, page="1", col=1, idx=1)
    g.close()
    log = EventLog(tmp_path / "feedback")
    log.append([_confirm(i + 1, *c) for i, c in enumerate(confirms)])
    return db_path, log


def _specs(tmp_path, rows):
    p = tmp_path / "specs.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return p


def _chars(db_path):
    g = GlyphDB(db_path)
    try:
        return dict(g.conn.execute("SELECT instance_id, char FROM admissions").fetchall())
    finally:
        g.close()


def _stale(tmp_path):
    p = tmp_path / "feedback" / "lists" / "stale_verdicts.tsv"
    return p.read_text(encoding="utf-8") if p.exists() else ""

AI = "claude-CV3-AI"
HIGH = {"conf": "high"}


class _Store:
    """假产物库：{(册, 页): [(列, 格, sub, 整理本字)]}。"""

    def __init__(self, pages):
        self.pages = pages

    def read(self, book, step, key, kind):
        rows = self.pages.get((book, int(key.lstrip("p") or 0)))
        if rows is None:
            return None
        return SimpleNamespace(chars=[SimpleNamespace(col=c, slot=s, sub=sub, align_char=ch) for c, s, sub, ch in rows])


def _evs(tmp_path, batch):
    return list(EventLog(tmp_path / "feedback").read(batch))


def test_evict_keep_text_ai_level(tmp_path, monkeypatch):
    """殿本 6 格那种：看不清的刻例撤出库、字不动；人裁来路的不作废人裁，事件记 AI 级。"""
    db_path, log = _setup(tmp_path, monkeypatch,
                          [("v2:bk:1:1:1", "田", "human", 0), ("v2:bk:1:1:2", "城", "align", 1)],
                          [("bk:1:1:1", "田", "2026-10-01T00:00:00Z")])
    spec = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_text": True, "old_char": "田"},
                             {"v": "evict", "instance_id": "v2:bk:1:1:2", "keep_text": True, "old_char": "城"}])
    dry = GA.run(spec, decided_by=AI, basis="1× 看不清", log=lambda *_: None)
    assert dry["ok"] == 2 and not dry["refused"] and "applied" not in dry
    assert len(_chars(db_path)) == 2                              # dry-run 不动
    rep = GA.run(spec, decided_by=AI, basis="1× 看不清", apply=True, log=lambda *_: None)
    assert rep["applied"]["errors"] == [] and rep["applied"]["done"] == 2
    assert _chars(db_path) == {} and _stale(tmp_path) == ""      # 撤了，人裁没作废
    assert human_chars("bk", log, bind=False) == {"bk:1:1:1": "田"}
    evs = _evs(tmp_path, rep["batch"])
    assert len(evs) == 2 and all(e.kind == "glyph_audit" for e in evs)      # 不写人裁 confirm
    for e in evs:
        assert e.actor == "model" and e.payload["level"] == "ai" and e.payload["by"] == AI
        assert e.payload["channel"] == "script" and "keep_human" not in e.payload and e.payload["keep_text"]


def test_evict_human_without_keep_text_refused(tmp_path, monkeypatch):
    db_path, _ = _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "田", "human", 0)],
                        [("bk:1:1:1", "田", "2026-10-01T00:00:00Z")])
    rep = GA.run(_specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1"}]), decided_by=AI, basis="b",
                 apply=True, log=lambda *_: None)
    assert "applied" not in rep and "保留字" in rep["refused"][0]["why"]
    # 人裁定的不是这份的字：保留字对不上
    keep = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_text": True}])
    assert not GA.run(keep, decided_by=AI, basis="b", log=lambda *_: None)["refused"]
    assert _chars(db_path) == {"v2:bk:1:1:1": "田"} and _stale(tmp_path) == ""


def _no_blind_hold(monkeypatch):
    """12-11：放行闸缺省开「机器≠参校且不同义不同组的 B 档不放」（ref_diff_blind，Sheldon 12-10）。本文件测的是
    改标/消费的其余闸，用的 鍇/錯 恰是这种对，先关掉盲二选一闸以免盖住被测逻辑；闸本身另有测试。"""
    monkeypatch.setattr("guji_manager.collect.ref_diff_blind", lambda *a, **k: False)


def test_relabel_machine_passes_gate(tmp_path, monkeypatch):
    _no_blind_hold(monkeypatch)
    """鍇→錯 那种：机器来路刻例，整理本字＝新字（B 档）、高把握 → 改标，仍是机器来路。"""
    db_path, _ = _setup(tmp_path, monkeypatch, [("v2:bk:73:2:10", "鍇", "auto", 0)], [])
    store = _Store({("bk", 73): [(2, 10, "", "錯")]})
    spec = _specs(tmp_path, [{"v": "relabel", "instance_id": "v2:bk:73:2:10", "char": "錯", "old_char": "鍇",
                              "ruling": {"conf": "high", "ev": ["vision"]}}])
    rep = GA.run(spec, decided_by=AI, basis="文意＋看图", apply=True, store=store, log=lambda *_: None)
    assert not rep["refused"] and rep["applied"]["errors"] == [], rep
    assert rep["rows"][0]["gate"]["tier"] == "B" and rep["rows"][0]["gate"]["ref_src"] == "align_ref"
    assert _chars(db_path) == {"v2:bk:73:2:10": "錯"} and _stale(tmp_path) == ""
    g = GlyphDB(db_path)
    prov, ev = g.conn.execute("SELECT provenance, evidence FROM admissions WHERE instance_id='v2:bk:73:2:10'").fetchone()
    g.close()
    ev = json.loads(ev)
    assert prov == "auto" and ev["level"] == "ai" and ev["decided_by"] == AI and ev["gate"]["ref"] == "錯"
    e = _evs(tmp_path, rep["batch"])[0]
    assert e.actor == "model" and e.payload["level"] == "ai" and e.payload["provenance"] == "auto"


def test_relabel_refused_by_gate(tmp_path, monkeypatch):
    _no_blind_hold(monkeypatch)
    _setup(tmp_path, monkeypatch, [("v2:bk:73:2:10", "鍇", "auto", 0)], [])
    store = _Store({("bk", 73): [(2, 10, "", "錯")]})
    row = {"v": "relabel", "instance_id": "v2:bk:73:2:10", "char": "錯"}
    # 把握不是 high
    rep = GA.run(_specs(tmp_path, [dict(row, conf="mid")]), decided_by=AI, basis="b", store=store, log=lambda *_: None)
    assert "放行闸" in rep["refused"][0]["why"]
    # 组外、整理本也不是这个字（C 档）
    st2 = _Store({("bk", 73): [(2, 10, "", "鍇")]})
    rep = GA.run(_specs(tmp_path, [dict(row, ruling=HIGH)]), decided_by=AI, basis="b", store=st2, log=lambda *_: None)
    assert "放行闸" in rep["refused"][0]["why"] and "C 档" in rep["refused"][0]["why"]
    # 清单写的整理本字与产物不一致：拒
    rep = GA.run(_specs(tmp_path, [dict(row, ruling=HIGH, ref="錯")]), decided_by=AI, basis="b", store=st2,
                 log=lambda *_: None)
    assert "align_ref" in rep["refused"][0]["why"]
    # 产物里没有这页：用清单的 ref，报告记 spec
    rep = GA.run(_specs(tmp_path, [dict(row, ruling=HIGH, ref="錯")]), decided_by=AI, basis="b", store=_Store({}),
                 log=lambda *_: None)
    assert not rep["refused"] and rep["rows"][0]["gate"]["ref_src"] == "spec"


def test_relabel_human_refused(tmp_path, monkeypatch):
    db_path, _ = _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "别", "human", 0)],
                        [("bk:1:1:1", "别", "2026-10-01T00:00:00Z")])
    rep = GA.run(_specs(tmp_path, [{"v": "relabel", "instance_id": "v2:bk:1:1:1", "char": "別", "ref": "別",
                                    "conf": "high"}]), decided_by=AI, basis="b", apply=True, store=_Store({}),
                 log=lambda *_: None)
    assert "applied" not in rep and "人裁来路" in rep["refused"][0]["why"]
    assert _chars(db_path) == {"v2:bk:1:1:1": "别"}


def test_needs_ai_name_level_and_basis(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "田", "align", 0)], [])
    spec = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1"}])
    with pytest.raises(SystemExit):
        GA.run(spec, decided_by="Sheldon", basis="b")             # 人名走 keep-human
    with pytest.raises(SystemExit):
        GA.run(spec, decided_by=AI, basis="")
    with pytest.raises(SystemExit):
        GA.run(spec, decided_by=AI, basis="b", level="human")
    with pytest.raises(ValueError):
        GA.load_specs(_specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:*"}]))
    with pytest.raises(ValueError):
        GA.load_specs(_specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "twin": "bk:1:1:1"}]))


def test_load_cv3_decisions_array(tmp_path):
    p = tmp_path / "d.json"
    p.write_text(json.dumps([
        {"id": "v2:vol02:186:6:4", "cur": "三", "status": "evict_keep", "level": "ai", "decided_by": "x"},
        {"id": "v2:vol17:73:2:10", "cur": "鍇", "status": "relabel", "char": "錯"}], ensure_ascii=False),
        encoding="utf-8")
    rows, _sha = GA.load_specs(p)
    assert rows[0]["v"] == "evict" and rows[0]["keep_text"] and rows[0]["old_char"] == "三"
    assert rows[1]["v"] == "relabel" and rows[1]["char"] == "錯" and rows[1]["old_char"] == "鍇"


def _ai_event(seq, iid, **p):
    base = {"instance_id": iid, "level": "ai", "by": AI, "channel": "script", "decided_by": AI,
            "basis": "b", "list_sha": "x"}
    return make_event("ai", seq, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key=iid),
                      {**base, **p}, actor="model")


def test_consumer_guards_ai_level(tmp_path, monkeypatch):
    _no_blind_hold(monkeypatch)
    """事件不经入口直写：消费器同样把关，不作废人裁。"""
    db_path, _ = _setup(tmp_path, monkeypatch,
                        [("v2:bk:1:1:1", "田", "human", 0), ("v2:bk:73:2:10", "鍇", "auto", 1)],
                        [("bk:1:1:1", "田", "2026-10-01T00:00:00Z")])
    cases = [
        (_ai_event(1, "v2:bk:1:1:1", v="evict"), "保留字"),                     # 人裁来路普通撤库
        (_ai_event(2, "v2:bk:1:1:1", v="relabel", char="由",
                   gate={"machine": "田", "ref": "由", "ruling": HIGH}), "人裁来路"),
        (_ai_event(3, "v2:bk:73:2:10", v="relabel", char="錯",
                   gate={"machine": "X", "ref": "錯", "ruling": HIGH}), "机器首选"),
        (_ai_event(4, "v2:bk:73:2:10", v="relabel", char="錯",
                   gate={"machine": "鍇", "ref": "鍇", "ruling": HIGH}), "放行闸"),
        (_ai_event(5, "v2:bk:73:2:10", v="relabel", char="錯", by="Sheldon",
                   gate={"machine": "鍇", "ref": "錯", "ruling": HIGH}), "AI 名"),
        (_ai_event(6, "v2:bk:1:1:1", v="evict", keep_text=True, keep_human=True), "keep_human"),
    ]
    for ev, want in cases:
        r = glyph_audit([(ev, None)], db_path=str(db_path))
        assert r.errors and want in r.errors[0], (want, r.errors)
    user_ev = make_event("ai", 7, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key="v2:bk:73:2:10"),
                         {"v": "evict", "instance_id": "v2:bk:73:2:10", "level": "ai", "by": AI, "decided_by": AI,
                          "basis": "b", "list_sha": "x"}, actor="user")
    assert "actor=model" in glyph_audit([(user_ev, None)], db_path=str(db_path)).errors[0]
    assert _chars(db_path) == {"v2:bk:1:1:1": "田", "v2:bk:73:2:10": "鍇"} and _stale(tmp_path) == ""
    ok = _ai_event(8, "v2:bk:73:2:10", v="relabel", char="錯", gate={"machine": "鍇", "ref": "錯", "ruling": HIGH})
    assert glyph_audit([(ok, None)], db_path=str(db_path)).errors == []
    assert _chars(db_path)["v2:bk:73:2:10"] == "錯"


def test_last_human_ignores_ai_pins_and_volume_renames(tmp_path, monkeypatch):
    """12-04 CV0：殿本 u9384（01:56:8:-1）09-07 人裁「大」、11-12 ZM-cmpqc（覆盖表判 ai）「天」、12-02 人裁「大」写在新名 `01:` 下。
    「最后人裁」要读成「大」：AI 钉不算人裁，册名 vol01／01 视同一格。"""
    db_path, log = _setup(tmp_path, monkeypatch, [("v2:vol01:56:8:-1", "大", "human", 0)], [])

    def ev(batch, key, shape, ts, actor="user", **extra):
        bk, pg, col, slot = key.split(":")
        return make_event(batch, 1, "confirm",
                          EventTarget(step="char_decide", unit="cell", key=key, book=bk, page=int(pg), col=int(col)),
                          {"v": "confirm", "shape": shape, **extra}, actor=actor, source_format="server", ts=ts)

    log.append([ev("vol01-51-60-decide~q", "vol01:56:8:-1", "大", "2026-09-07T18:41:33Z", level="human", by="u@x",
                   channel="console"),
                ev("ZM-cmpqc-vol01-2026-11-12", "vol01:56:8:-1", "天", "2026-11-12T02:52:20Z")])
    keep = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:vol01:56:8:-1", "keep_text": True, "old_char": "大"}])
    assert not GA.run(keep, decided_by=AI, basis="b", log=lambda *_: None)["refused"]      # 天 是 AI 钉，不算
    log.append([ev("ZM-restore-user-cmpqc-20261202", "01:56:8:-1", "由", "2026-12-02T06:22:56Z", level="human",
                   by="ZM", channel="script")])
    rep = GA.run(keep, decided_by=AI, basis="b", log=lambda *_: None)     # 新名下更晚的人裁「由」压过 09-07 的「大」
    assert rep["refused"] and "'由'" in rep["refused"][0]["why"], rep
    from guji_manager.feedback.glyph_audit import _latest_human_shapes
    assert _latest_human_shapes(["v2:vol01:56:8:-1"]) == {"vol01:56:8:-1": "由"}


def test_last_human_skips_voided(tmp_path, monkeypatch):
    """12-05 QTW 059:153:4:20：作废行（u_void）记着的人裁、原事件没删的，不算「最后人裁」；u_unvoid 撤销作废后又算。"""
    db_path, log = _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "巾", "human", 0)],
                          [("bk:1:1:1", "也", "2026-10-01T00:00:00Z"), ("bk:1:1:1", "巾", "2026-12-02T00:00:00Z")])
    from guji_manager.feedback.glyph_audit import _latest_human_shapes
    assert _latest_human_shapes(["v2:bk:1:1:1"]) == {"bk:1:1:1": "巾"}
    last = [e for e in EventLog(tmp_path / "feedback").read("b") if e.payload.get("shape") == "巾"][0]
    vd = tmp_path / "feedback" / "lists" / "u_void"
    vd.mkdir(parents=True)
    (vd / "bk.jsonl").write_text(json.dumps({"kind": "u_void", "stream": "events", "id": last.id}) + "\n", encoding="utf-8")
    assert _latest_human_shapes(["v2:bk:1:1:1"]) == {"bk:1:1:1": "也"}
    keep = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_text": True}])
    assert "'也'" in GA.run(keep, decided_by=AI, basis="b", log=lambda *_: None)["refused"][0]["why"]
    with open(vd / "bk.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": "u_unvoid", "stream": "events", "id": last.id}) + "\n")
    assert not GA.run(keep, decided_by=AI, basis="b", log=lambda *_: None)["refused"]
