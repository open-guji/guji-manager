# -*- coding: utf-8 -*-
"""人裁刻例改标／撤重复、不作废人裁的入口（`guji glyph-db keep-human`，ops/keep_human.py，2026-12-01）。"""

from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from open_guji_cv.clustering.glyph_db import GlyphDB
from open_guji_cv.feedback.events import EventLog, EventTarget, make_event
from open_guji_cv.feedback.lookup import human_chars

from guji_manager.feedback.glyph_audit import cell_key, glyph_audit, same_cell
from guji_manager.ops import keep_human as KH


def _png(k=0):
    img = np.full((64, 64), 255, np.uint8)
    cv2.rectangle(img, (10 + k, 10), (50, 50 - k), 0, 3)
    return cv2.imencode(".png", img)[1].tobytes()


def _confirm(seq, key, shape, ts):
    bk, pg, col, slot = key.split(":")
    return make_event("b", seq, "confirm",
                      EventTarget(step="char_decide", unit="cell", key=key, book=bk,
                                  page=int(pg), col=int(col), slot=int(slot) if slot.isdigit() else None),
                      {"v": "confirm", "shape": shape, "level": "human", "by": "u@x", "channel": "console"}, source_format="server", ts=ts)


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


def test_cell_key_forms():
    assert cell_key("v2:vol01:7:6:18") == ("vol01:7:6:18", "src")
    assert cell_key("vol01:7:6:18") == ("vol01:7:6:18", "bare")
    assert cell_key("v2~r2~vol02~9~9~10b") == ("vol02:9:9:10b", "old_cut")
    assert cell_key("qiefen-boundfix-evicted:v2:vol01:87:7:8b") == ("vol01:87:7:8b", "old_cut")
    assert same_cell("v2:01:11:6:10", "v2:1:11:6:10") and same_cell("vol01:7:6:18", "v2:vol01:7:6:18")
    assert not same_cell("v2:1:11:6:10", "v2:1:11:6:11")
    assert not same_cell("v2~r2~vol02~9~9~10b", "v2:vol02:9:9:10b")


def test_relabel_keeps_human_ruling(tmp_path, monkeypatch):
    db_path, log = _setup(tmp_path, monkeypatch,
                          [("v2:bk:1:1:1", "别", "human", 0), ("bk:1:1:1", "别", "human", 1),
                           ("v2~r2~bk~9~9~10b", "别", "human", 2)],
                          [("bk:1:1:1", "别", "2026-10-01T00:00:00Z"), ("bk:9:9:10b", "别", "2026-09-27T00:00:00Z")])
    spec = _specs(tmp_path, [
        {"kind": "glyph_audit", "key": i, "payload": {"v": "relabel", "char": "別", "instance_id": i, "source": "s"}}
        for i in ("v2:bk:1:1:1", "bk:1:1:1", "v2~r2~bk~9~9~10b")])
    dry = KH.run(spec, decided_by="Sheldon", basis="别改別归一 12-01", apply=False, log=lambda *_: None)
    assert dry["ok"] == 3 and dry["confirms"] == 1 and not dry["refused"]
    assert _chars(db_path)["bk:1:1:1"] == "别"                  # 不加 --apply 不动
    rep = KH.run(spec, decided_by="Sheldon", basis="别改別归一 12-01", apply=True, log=lambda *_: None)
    assert rep["applied"]["errors"] == [] and rep["applied"]["done"] == 3
    assert set(_chars(db_path).values()) == {"別"}
    assert _stale(tmp_path) == ""                               # 没作废
    assert human_chars("bk", log, bind=False)["bk:1:1:1"] == "別"
    new = [e for e in EventLog(tmp_path / "feedback").read(rep["batch"]) if e.kind == "confirm"]
    assert len(new) == 1 and new[0].reviewer == "Sheldon" and new[0].payload["basis"] == "别改別归一 12-01"
    assert new[0].payload["list_sha"] == rep["list_sha"]
    g = GlyphDB(db_path)
    ev = json.loads(g.conn.execute("SELECT evidence FROM admissions WHERE instance_id='bk:1:1:1'").fetchone()[0])
    g.close()
    assert ev["kept_human"] and ev["decided_by"] == "Sheldon"


def test_whole_list_refused_if_one_line_bad(tmp_path, monkeypatch):
    db_path, _ = _setup(tmp_path, monkeypatch,
                        [("v2:bk:1:1:1", "别", "human", 0), ("v2:bk:1:1:2", "别", "human", 1),
                         ("v2:bk:1:1:3", "别", "align", 2)],
                        [("bk:1:1:1", "别", "2026-10-01T00:00:00Z"), ("bk:1:1:2", "另", "2026-10-02T00:00:00Z")])
    spec = _specs(tmp_path, [{"v": "relabel", "instance_id": i, "char": "別"}
                             for i in ("v2:bk:1:1:1", "v2:bk:1:1:2", "v2:bk:1:1:3")])
    rep = KH.run(spec, decided_by="S", basis="b", apply=True, log=lambda *_: None)
    assert "applied" not in rep and len(rep["refused"]) == 2, rep["refused"]
    assert set(_chars(db_path).values()) == {"别"}


def test_needs_basis_and_explicit_list(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "别", "human", 0)], [])
    spec = _specs(tmp_path, [{"v": "relabel", "instance_id": "v2:bk:1:1:1", "char": "別"}])
    with pytest.raises(SystemExit):
        KH.run(spec, decided_by="S", basis="", apply=True)
    with pytest.raises(ValueError):
        KH.load_specs(_specs(tmp_path, [{"v": "relabel", "instance_id": "v2:bk:*", "char": "別"}]))
    with pytest.raises(ValueError):
        KH.load_specs(_specs(tmp_path, [{"v": "relabel", "instance_id": f"v2:bk:1:1:{i}", "char": "別"}
                                        for i in range(KH.MAX_LINES + 1)]))


def test_consumer_refuses_keep_human_without_new_ruling(tmp_path, monkeypatch):
    db_path, _ = _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "别", "human", 0)],
                        [("bk:1:1:1", "别", "2026-10-01T00:00:00Z")])
    p = {"v": "relabel", "char": "別", "instance_id": "v2:bk:1:1:1", "keep_human": True,
         "basis": "b", "decided_by": "S", "list_sha": "x"}
    ev = make_event("kh", 1, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key="v2:bk:1:1:1"), p)
    r = glyph_audit([(ev, None)], db_path=str(db_path))
    assert r.errors and "最后一条人裁" in r.errors[0]
    assert _chars(db_path)["v2:bk:1:1:1"] == "别" and _stale(tmp_path) == ""
    p2 = dict(p, basis="")
    ev2 = make_event("kh", 2, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key="v2:bk:1:1:1"), p2)
    assert "缺 basis" in glyph_audit([(ev2, None)], db_path=str(db_path)).errors[0]


def test_evict_pure_duplicate(tmp_path, monkeypatch):
    db_path, log = _setup(tmp_path, monkeypatch,
                          [("v2:01:1:1:1", "達", "human", 0), ("v2:1:1:1:1", "達", "human", 0),
                           ("v2:01:1:1:2", "臻", "human", 0), ("v2:1:1:1:2", "臻", "human", 3)],
                          [("01:1:1:1", "達", "2026-11-27T00:00:00Z")])
    bad = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:01:1:1:2", "twin": "v2:1:1:1:2"}])
    rep = KH.run(bad, decided_by="S", basis="b", apply=True, log=lambda *_: None)
    assert rep["refused"] == [] and rep["applied"]["errors"]       # 图块不同：消费器拒
    assert "v2:01:1:1:2" in _chars(db_path)
    good = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:01:1:1:1", "twin": "v2:1:1:1:1"}])
    rep = KH.run(good, decided_by="S", basis="册名统一后旧号重复", apply=True, log=lambda *_: None)
    assert rep["applied"]["errors"] == []
    ch = _chars(db_path)
    assert "v2:01:1:1:1" not in ch and ch["v2:1:1:1:1"] == "達"
    assert _stale(tmp_path) == ""
    assert human_chars("01", log, bind=False) == {"01:1:1:1": "達"}
    both = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:1:1:1:1", "twin": "v2:01:1:1:1"}])
    assert KH.run(both, decided_by="S", basis="b", apply=False, log=lambda *_: None)["refused"]


def _alias_books(tmp_path):
    (tmp_path / "books").mkdir(exist_ok=True)
    (tmp_path / "books" / "01.yaml").write_text("aliases: [vol01]\n", encoding="utf-8")


def test_renamed_volume_keys_match(tmp_path, monkeypatch):
    """册改名（vol01→01，册 yaml aliases）：事件读出来是 01:…，库里仍是 v2:vol01:…（12-01 CV3 演练）。"""
    from guji_manager.feedback import glyph_audit as GA
    _alias_books(tmp_path)
    db_path, log = _setup(tmp_path, monkeypatch,
                          [("v2:vol01:1:1:1", "别", "human", 0), ("vol01:1:1:1", "别", "human", 1),
                           ("v2:vol01:1:1:2", "别", "human", 2)],
                          [("vol01:1:1:1", "别", "2026-10-01T00:00:00Z"), ("vol01:1:1:2", "别", "2026-10-01T00:00:00Z")])
    GA._AMAP_MEMO[:] = [0.0, None, None]
    assert GA.event_key("v2:vol01:1:1:1") == "01:1:1:1"
    assert GA._latest_human_shapes(["v2:vol01:1:1:1"]) == {"01:1:1:1": "别"}
    g = GlyphDB(db_path)
    assert GA.db_id_for(g, "01:1:1:2") == "v2:vol01:1:1:2" and GA.db_id_for(g, "01:9:9:9") == "v2:01:9:9:9"
    g.close()
    spec = _specs(tmp_path, [{"v": "relabel", "instance_id": i, "char": "別"} for i in ("v2:vol01:1:1:1", "vol01:1:1:1")])
    rep = KH.run(spec, decided_by="Sheldon", basis="b", apply=True, log=lambda *_: None)
    assert not rep["refused"] and rep["confirms"] == 1 and rep["applied"]["errors"] == []
    assert _stale(tmp_path) == ""
    # 普通改标（不走入口）：最后一条人裁是旧字 → 作废，作废标记按新册名写，cv 才认得
    ev = make_event("x", 1, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key="v2:vol01:1:1:2"),
                    {"v": "relabel", "char": "另", "instance_id": "v2:vol01:1:1:2"})
    assert not glyph_audit([(ev, None)], db_path=str(db_path)).errors
    assert _stale(tmp_path).startswith("01:1:1:2\t")


def test_lib_ops_see_old_volume_names(tmp_path, monkeypatch):
    """库文一致、回库、人裁计数：册改名后旧名下的实例也认（12-01，同 #1485）。"""
    from guji_manager.feedback import glyph_audit as GA
    from guji_manager.ops import lib_backfill as LB
    from guji_manager.ops import lib_text_check as LT
    _alias_books(tmp_path)
    db_path, _ = _setup(tmp_path, monkeypatch,
                        [("v2:vol01:1:1:1", "别", "human", 0), ("v2:01:1:1:2", "王", "align", 1),
                         ("v2:vol010:1:1:3", "玉", "align", 2)], [])
    GA._AMAP_MEMO[:] = [0.0, None, None]
    assert GA.book_names("01") == ["01", "vol01"]
    assert GA.renamed_iid("v2:vol01:1:1:1") == "v2:01:1:1:1" and GA.renamed_iid("vol01:1:1:1") == "vol01:1:1:1"
    rows = LT.lib_rows(db_path, "01")
    assert set(rows) == {"01:1:1:1", "01:1:1:2"} and rows["01:1:1:1"]["iid"] == "v2:vol01:1:1:1"
    st = LB.lib_state(db_path)
    assert "v2:01:1:1:1" in st["in_lib"] and "v2:vol01:1:1:1" in st["in_lib"]


def test_evict_keep_text_keeps_human_ruling(tmp_path, monkeypatch):
    """撤库保留字（审阅页 evict_keep，2026-12-02 史記自检批 1）：只撤刻例，人裁不作废；机器来路的照撤。"""
    db_path, log = _setup(tmp_path, monkeypatch,
                          [("v2:bk:1:1:1", "田", "human", 0), ("v2:bk:1:1:2", "城", "align", 1)],
                          [("bk:1:1:1", "田", "2026-10-01T00:00:00Z")])
    spec = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_text": True, "old_char": "田"},
                             {"v": "evict", "instance_id": "v2:bk:1:1:2", "keep_text": True, "old_char": "城"}])
    rep = KH.run(spec, decided_by="Sheldon", basis="批1页撤库保留字", apply=True, log=lambda *_: None)
    assert not rep["refused"] and rep["confirms"] == 0 and rep["applied"]["errors"] == [], rep
    assert _chars(db_path) == {}
    assert _stale(tmp_path) == ""                               # 没作废
    assert human_chars("bk", log, bind=False) == {"bk:1:1:1": "田"}
    evs = [e for e in EventLog(tmp_path / "feedback").read(rep["batch"])]
    assert all(e.payload["keep_text"] and e.payload["keep_human"] and "twin" not in e.payload for e in evs)


def test_evict_keep_text_refused_when_ruling_differs(tmp_path, monkeypatch):
    db_path, _ = _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "田", "human", 0)],
                        [("bk:1:1:1", "由", "2026-10-01T00:00:00Z")])
    spec = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_text": True}])
    rep = KH.run(spec, decided_by="S", basis="b", apply=True, log=lambda *_: None)
    assert "applied" not in rep and "保留字" in rep["refused"][0]["why"]
    bad = _specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_text": True, "old_char": "由"}])
    assert "旧字" in KH.run(bad, decided_by="S", basis="b", log=lambda *_: None)["refused"][0]["why"]
    # 消费器同样把关（事件不经入口直写）
    p = {"v": "evict", "instance_id": "v2:bk:1:1:1", "keep_human": True, "keep_text": True,
         "basis": "b", "decided_by": "S", "list_sha": "x"}
    ev = make_event("kh", 1, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key="v2:bk:1:1:1"), p)
    r = glyph_audit([(ev, None)], db_path=str(db_path))
    assert r.errors and "保留字" in r.errors[0]
    assert _chars(db_path) == {"v2:bk:1:1:1": "田"} and _stale(tmp_path) == ""
    # 没有 keep_text 又没 twin：仍按撤重复的闸拒
    ev2 = make_event("kh", 2, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key="v2:bk:1:1:1"),
                     {k: v for k, v in p.items() if k != "keep_text"})
    assert "twin" in glyph_audit([(ev2, None)], db_path=str(db_path)).errors[0]


def test_keep_text_spec_only_for_twinless_evict(tmp_path):
    with pytest.raises(ValueError):
        KH.load_specs(_specs(tmp_path, [{"v": "relabel", "instance_id": "v2:bk:1:1:1", "char": "別", "keep_text": True}]))
    with pytest.raises(ValueError):
        KH.load_specs(_specs(tmp_path, [{"v": "evict", "instance_id": "v2:bk:1:1:1", "twin": "bk:1:1:1", "keep_text": True}]))


def test_pair_audit_evict_keep_goes_to_keep_list(tmp_path, monkeypatch):
    """审阅页 evict_keep 不出普通事件（2026-12-02 起单列 keep-human 清单）；清单经 keep-human 落：人裁不作废。"""
    from guji_manager.review_pages import pair_audit as PA
    db_path, log = _setup(tmp_path, monkeypatch, [("v2:bk:1:1:1", "田", "human", 0)],
                          [("bk:1:1:1", "田", "2026-10-01T00:00:00Z")])
    decs = [{"id": "v2:bk:1:1:1", "cur": "田", "status": "evict_keep"},
            {"id": "v2:bk:1:1:2", "cur": "城", "status": "evict"}]
    specs = PA.to_specs(decs, "bk", "s:lib_audit")
    assert [s["key"] for s in specs] == ["v2:bk:1:1:2"] and specs[0]["payload"]["review"]
    keep = PA.keep_specs(decs, "s:lib_audit")
    rep = KH.run(_specs(tmp_path, keep), decided_by="Sheldon", basis="b", apply=True, log=lambda *_: None)
    assert not rep["refused"] and rep["applied"]["errors"] == []
    assert _chars(db_path) == {} and _stale(tmp_path) == ""


def test_pair_events_apply_provenance_ok_keep(tmp_path, monkeypatch):
    """review-pages pair-events lib_audit --apply（2026-12-02 SJ／Sheldon 要）：每条事件带人裁来源；
    翻过页没点的出 ok；evict_keep 单列清单、自动走 keep-human（人裁不作废）。"""
    from guji_manager.review_pages.__main__ import main
    db_path, _ = _setup(tmp_path, monkeypatch,
                        [("v2:bk:1:1:1", "田", "human", 0), ("v2:bk:1:1:2", "田", "align", 1), ("v2:bk:1:1:3", "田", "align", 2)],
                        [("bk:1:1:1", "田", "2026-10-01T00:00:00Z")])
    items = tmp_path / "la.items.json"
    items.write_text(json.dumps([dict(char="田", tiles=[dict(id=f"v2:bk:1:1:{k}") for k in (1, 2, 3)])]), encoding="utf-8")
    res = tmp_path / "res"; res.mkdir()
    (res / "i1.json").write_text(json.dumps(dict(id="v2:bk:1:1:1", char="田", how="click", v="evict_keep", t=1)), encoding="utf-8")
    (res / "i3.json").write_text(json.dumps(dict(id="v2:bk:1:1:3", char="田", how="click", v="relabel", to="由", t=1)), encoding="utf-8")
    (res / "s0.json").write_text(json.dumps(dict(kind="secs", page=0, secs=5, ids=[f"v2:bk:1:1:{k}" for k in (1, 2, 3)])), encoding="utf-8")
    out = tmp_path / "ev.jsonl"
    main(["pair-events", "lib_audit", "--items", str(items), "--results", str(res), "--book", "bk", "--out", str(out),
          "--apply", "--batch", "la-b1", "--reviewer", "Sheldon"])
    assert out.with_suffix(".keep_human.jsonl").exists()
    log = EventLog(tmp_path / "feedback")
    evs = log.read("la-b1")
    assert sorted(e.payload["v"] for e in evs) == ["ok", "relabel"]
    assert all(e.payload["level"] == "human" and e.payload["by"] == "Sheldon" and e.payload["channel"] == "console"
               and e.actor == "user" for e in evs)
    kh = log.read("la-b1-keep")
    assert len(kh) == 1 and kh[0].payload["keep_text"] and kh[0].payload["decided_by"] == "Sheldon"
    left = _chars(db_path)
    assert "v2:bk:1:1:1" not in left and left["v2:bk:1:1:2"] == "田"     # 撤库保留字已撤；ok 的不动
    assert _stale(tmp_path) == ""                                       # 人裁没作废
    assert human_chars("bk", log, bind=False) == {"bk:1:1:1": "田"}
