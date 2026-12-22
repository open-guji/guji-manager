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
    assert info == {"targets": 3, "removed_exemplars": 2, "already_absent": 1}   # i1、i4 摘；i5 本来就不是刻例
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
