"""`guji db history`：按 (tbl, ws) 走索引查文件改动记录，回 imports 取 actor（12-03 CV3 查殿本 codepoints.yaml 报 500）。"""

from __future__ import annotations

import json

import pytest


@pytest.fixture
def conn():
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    c = Conn(SqliteBackend())
    cur = c.cursor()
    cur.execute("INSERT INTO imports (import_id, source, git_commit, actor) VALUES (1, 'push', 'push:a@1', 'ZM-切分')")
    cur.execute("INSERT INTO imports (import_id, source, git_commit, actor) VALUES (2, 'push', 'push:a@5', NULL)")
    rows = [
        (1, 1, "files", "insert", "a", ["config/codepoints.yaml"], None, "s1"),
        (2, 1, "source_files", "insert", "a", ["config/codepoints.yaml"], None, "t1"),
        (3, 1, "files", "insert", "a", ["config/other.yaml"], None, "o1"),
        (4, 1, "files", "insert", "b", ["config/codepoints.yaml"], None, "b1"),   # 别的工作区
        (5, 2, "files", "update", "a", ["config/codepoints.yaml"], "s1", "s2"),
        (6, 2, "events", "insert", "a", ["feedback/events/x.jsonl", "e1"], None, "e"),
    ]
    for rev, iid, tbl, op, ws, pk, old, new in rows:
        cur.execute("INSERT INTO changes (rev, import_id, tbl, op, ws, pk, old_sha, new_sha) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (rev, iid, tbl, op, ws, json.dumps(pk, ensure_ascii=False), old, new))
    return c


def test_history_newest_first_with_actor(conn):
    from guji_manager.datastore.history import file_history
    res = file_history(conn, "a", ["config/codepoints.yaml"])
    hits = res["files"]["config/codepoints.yaml"]
    assert [h["rev"] for h in hits] == [5, 2, 1]
    assert hits[0]["new_sha"] == "s2" and hits[0]["actor"] is None and hits[0]["source"] == "push:a@5"
    assert hits[2]["actor"] == "ZM-切分" and hits[2]["tbl"] == "files"


def test_history_tables_and_limit(conn):
    from guji_manager.datastore.history import file_history
    assert [h["rev"] for h in file_history(conn, "a", ["config/codepoints.yaml"], tables=("files",), limit=1)
            ["files"]["config/codepoints.yaml"]] == [5]
    ev = file_history(conn, "a", ["feedback/events/x.jsonl"], tables=("events",))["files"]["feedback/events/x.jsonl"]
    assert ev[0]["pk"] == ["feedback/events/x.jsonl", "e1"]


def test_history_rejects_unknown_table(conn):
    from guji_manager.datastore.history import file_history
    with pytest.raises(SystemExit):
        file_history(conn, "a", ["x"], tables=("glyph_instances",))
