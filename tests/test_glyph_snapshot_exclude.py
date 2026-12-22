"""字形库快照的排除名单（殿本 g27，2026-12-22）：只在钉版库里摘刻例，实例与台账不动，名单进清单。"""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from guji_manager.ops.glyph_snapshot import apply_exclude, load_exclude


def _db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
    CREATE TABLE instances (instance_id TEXT PRIMARY KEY);
    CREATE TABLE admissions (instance_id TEXT, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT);
    CREATE TABLE glyphs (glyph_id INTEGER PRIMARY KEY, char TEXT, status TEXT, n_confirmed INTEGER);
    CREATE TABLE exemplars (glyph_id INTEGER, instance_id TEXT, role TEXT, added_at TEXT);
    """)
    c.executemany("INSERT INTO glyphs VALUES (?,?,?,?)", [(1, "甲", "stable", 3), (2, "乙", "sparse", 1)])
    rows = [("i1", 1, "human", "{}"), ("i2", 1, "auto", json.dumps({"batch": "B1"})),
            ("i3", 1, "auto", json.dumps({"batch": "B1"})), ("i4", 2, "auto", json.dumps({"batch": "B2"})),
            ("i5", 2, "human", "{}")]
    for iid, gid, pv, ev in rows:
        c.execute("INSERT INTO instances VALUES (?)", (iid,))
        c.execute("INSERT INTO admissions VALUES (?,?,?,?,'t')", (iid, "x", pv, ev))
        if iid != "i5":                      # i5：有实例、没进刻例
            c.execute("INSERT INTO exemplars VALUES (?,?,'seed','t')", (gid, iid))
    c.commit()
    return SimpleNamespace(conn=c)


def test_load_exclude_tsv_and_plain(tmp_path):
    t = tmp_path / "a.tsv"
    t.write_text("册\t实例号\t库标\n01\tv2:01:1:1:1\t甲\n01\tv2:01:1:1:2\t乙\n01\tv2:01:1:1:1\t甲\n", encoding="utf-8")
    ex = load_exclude(t, "b2, b1")
    assert ex["instances"] == ["v2:01:1:1:1", "v2:01:1:1:2"] and ex["batches"] == ["b1", "b2"]
    assert len(ex["list_sha256"]) == 64 and ex["list_name"] == "a.tsv"
    p = tmp_path / "b.txt"
    p.write_text("# 注释\nx1\nx2\n", encoding="utf-8")
    assert load_exclude(p)["instances"] == ["x1", "x2"]
    assert load_exclude(None, "") is None


def test_apply_exclude_instances_and_batch_leave_everything_else():
    db = _db()
    info = apply_exclude(db, {"instances": ["i1", "i5"], "batches": ["B2"]})
    assert info == {"targets": 3, "removed_exemplars": 2, "already_absent": 1, "emptied_glyphs": [[2, "乙"]]}   # i1、i4 摘；i5 本来就不是刻例
    c = db.conn
    assert {r[0] for r in c.execute("SELECT instance_id FROM exemplars")} == {"i2", "i3"}
    assert c.execute("SELECT count(*) FROM instances").fetchone()[0] == 5       # 实例不动
    assert c.execute("SELECT count(*) FROM admissions").fetchone()[0] == 5      # 台账不动
    assert c.execute("SELECT n_confirmed, status FROM glyphs WHERE glyph_id=1").fetchone() == (2, "sparse")   # 3→2 低于 K_MIN
    assert c.execute("SELECT count(*) FROM glyphs WHERE glyph_id=2").fetchone()[0] == 0                       # 空字头删掉


def test_apply_exclude_rejects_typos():
    with pytest.raises(SystemExit, match="库里没有"):
        apply_exclude(_db(), {"instances": ["nope"], "batches": []})
    with pytest.raises(SystemExit, match="一条也没有"):
        apply_exclude(_db(), {"instances": [], "batches": ["NOPE"]})


def test_emptied_glyphs_listed():
    db = _db()
    info = apply_exclude(db, {"instances": ["i4"], "batches": []})        # 字头 2（乙）只有 i4 一条：摘空
    assert info["emptied_glyphs"] == [[2, "乙"]] and info["removed_exemplars"] == 1
    db = _db()
    assert apply_exclude(db, {"instances": ["i1"], "batches": []})["emptied_glyphs"] == []


def test_min_manager_blocks_old_manager(monkeypatch):
    import guji_manager
    from guji_manager.ops import glyph_snapshot as G
    man = {"exclude": {"instances": ["a"]}, "min_manager": G.MIN_MANAGER_EXCLUDE}
    monkeypatch.setattr(guji_manager, "__version__", "0.8.72")
    with pytest.raises(SystemExit, match="manager≥"):
        G.check_min_manager(man, "g27 清单")
    monkeypatch.setattr(guji_manager, "__version__", G.MIN_MANAGER_EXCLUDE)
    G.check_min_manager(man)
    G.check_min_manager({})            # 没写 min_manager 的老清单照常过
    monkeypatch.setattr(guji_manager, "__version__", "0.8.72")
    G.check_min_manager({"items": []})


def test_build_and_verify_refuse_old_manager(monkeypatch, tmp_path):
    import guji_manager
    from guji_manager.ops import glyph_snapshot as G
    man = {"exclude": {"instances": ["a"]}, "min_manager": "9.9.9", "items": [], "ws": "w"}
    monkeypatch.setattr(G, "load_manifest", lambda ws, n: man)
    monkeypatch.setattr(G, "pinned_db_path", lambda n: tmp_path / "x.db")
    monkeypatch.setattr(G, "_ws", lambda ws: __import__("contextlib").nullcontext())
    with pytest.raises(SystemExit, match="manager≥9.9.9"):
        G.build_pinned_db(tmp_path, 7)
    with pytest.raises(SystemExit, match="manager≥9.9.9"):
        G.verify_remote(tmp_path, 7)


def test_submit_raises_manager_min():
    from guji_manager.jobs.pin_min import raise_manager_min
    man = {"exclude": {"instances": ["a"]}, "min_manager": "0.8.73"}
    raw = {"book": "96mid1ogzk", "book_overrides": {"glyph_pin": 27}}
    assert raise_manager_min(raw, load=lambda b, p: man) == "0.8.73" and raw["manager_min"] == "0.8.73"
    raw = {"book": "96mid1ogzk", "book_overrides": {"glyph_pin": 27}, "manager_min": "0.8.80"}   # 已经更高：不降
    assert raise_manager_min(raw, load=lambda b, p: man) is None and raw["manager_min"] == "0.8.80"
    raw = {"book": "96mid1ogzk", "book_overrides": {"glyph_pin": 24}}
    assert raise_manager_min(raw, load=lambda b, p: {"items": []}) is None and "manager_min" not in raw   # 老清单不动单子
    raw = {"book": "96mid1ogzk", "book_overrides": {"glyph_pin": 24}}
    assert raise_manager_min(raw, load=lambda b, p: None) is None and "manager_min" not in raw


def test_snapshot_without_exclude_is_unchanged(monkeypatch, tmp_path):
    """不给名单：清单键集合与 digest 和改动前逐字节相同（没有 exclude／exclude_applied／min_manager）。"""
    import contextlib
    from guji_manager.ops import glyph_snapshot as G
    from guji_manager.ops import glyph_release_gate as RG
    items = [{"root": "gs", "path": "a.jsonl", "type": "txt", "sha256": "ab" * 32, "size": 1}]
    mp = tmp_path / "g1" / "manifest.json"
    monkeypatch.setattr(G, "collect", lambda ws: (items, []))
    monkeypatch.setattr(G, "borrow_how", lambda ws: {})
    monkeypatch.setattr(G, "versions", lambda ws: [])
    monkeypatch.setattr(G, "manifest_path", lambda ws, n: mp)
    monkeypatch.setattr(G, "_keep_local", lambda ws, it: None)
    monkeypatch.setattr(G, "_pending_marker", lambda w, n: tmp_path / "mk")
    monkeypatch.setattr(G, "build_key", lambda: {"k": 1})
    monkeypatch.setattr(G, "_ws", lambda ws: contextlib.nullcontext())
    monkeypatch.setattr(RG, "enforce", lambda *a, **k: {"ok": True})
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: None, raising=False)
    monkeypatch.setattr("guji_manager._cv.glyph_db_path", lambda: tmp_path / "g.db", raising=False)
    out = G.snapshot(tmp_path, require_clean=False, build=False)
    man = json.loads(mp.read_text(encoding="utf-8"))
    assert set(man) == {"version", "n", "ws", "rev", "created", "note", "digest", "borrow", "build", "items", "gate"}
    assert man["digest"] == G.items_digest(items) == out["digest"]
    assert "exclude" not in out and "exclude_applied" not in out
