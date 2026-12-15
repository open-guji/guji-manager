"""大模型文意裁定（feedback/rulings/*.jsonl）12-15 起独立成 ctx_ruling 表（从 events stream=rulings 拆出，Sheldon 定）。

核：目录归属、入库落新表且虚拟列由 raw 现算、推库三道闸（缺 u／换图源页表 rev／事件形状）对新表照样生效、作废与回填指向新表。
"""
from __future__ import annotations

import json

import pytest

from tests.test_push_gates import _commit, _git  # noqa: F401
from tests.test_push_gates import conn, repo  # noqa: F401


def _ruling(seq, u=None, batch="llm-1", **pl):
    p = {"cell": f"vol03:1:1:{seq}", "char": "曰", "conf": "high", "group": "dt", "prompt_ver": "dt-l2-1", "source": "llm",
         "level": "ai", "by": "session", "channel": "script", "ctx": {"hash": f"h{seq}", "left": "甲", "right": "乙"}, **pl}
    if u is not None:
        p["u"] = u
    return json.dumps({"id": f"evt_{batch}_{seq:06d}", "ts": "2026-12-15T00:00:00Z", "batch": batch, "seq": seq, "actor": "model",
                       "kind": "ctx_ruling", "payload": p,
                       "target": {"step": "seed_admit", "unit": "cell", "key": f"vol03:1:1:{seq}", "book": "vol03"}},
                      ensure_ascii=False)


def _files(lines, extra=None):
    f = {"W/workspace.yaml": b"id: tws\n", "W/books/vol03.yaml": "id: vol03\n".encode(),
         "W/feedback/rulings/llm-1.jsonl": "".join(x + "\n" for x in lines).encode()}
    f.update(extra or {})
    return f


def test_classify_rulings():
    from guji_manager.datastore.scope import EVENT_TABLES, classify
    assert classify("feedback/rulings/llm-1.jsonl") == "ctx_ruling"
    assert classify("feedback/rulings/ver_equiv.yaml") == "files"          # 版本等价登记表不是逐行事件
    assert classify("feedback/events/b1.jsonl") == "events"
    assert classify("feedback/uid/vol03.jsonl") == "uid_ledger"
    assert EVENT_TABLES == {"events", "ctx_ruling"}


def test_import_lands_in_ctx_ruling_with_virtual_columns(repo, conn):  # noqa: F811
    from guji_manager.datastore.importer import import_commit
    c = _commit(repo, _files([_ruling(1, u=77), _ruling(2)]), "c1")
    rep = import_commit(conn, repo, c)
    assert rep.per_table["ctx_ruling"]["insert"] == 2 and rep.per_table["events"]["insert"] == 0
    rows = conn.execute("SELECT id, book, cell, u, grp, prompt_ver, ctx_hash FROM ctx_ruling ORDER BY src_line").fetchall()
    assert [tuple(r) for r in rows] == [("evt_llm-1_000001", "vol03", "vol03:1:1:1", 77, "dt", "dt-l2-1", "h1"),
                                       ("evt_llm-1_000002", "vol03", "vol03:1:1:2", None, "dt", "dt-l2-1", "h2")]
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    assert conn.execute("SELECT tbl FROM source_files WHERE src_path = 'feedback/rulings/llm-1.jsonl'").fetchone()[0] == "ctx_ruling"
    again = import_commit(conn, repo, c)                                        # 再推：一行不动
    assert again.per_table["ctx_ruling"] == {**again.per_table["ctx_ruling"], "insert": 0, "update": 0, "delete": 0}


def test_old_events_rulings_rows_do_not_count_as_deleted(repo, conn):  # noqa: F811
    """搬家前后：库里 events 还留着旧 rulings 行时，新版推库不把它们当成「本地少了的行」去中止。"""
    from guji_manager.datastore.importer import import_commit, load_existing
    conn.execute("INSERT INTO workspaces (ws, dir, src_path, src_line, raw, rev) VALUES ('tws', 'W', 'workspace.yaml', 0, 'id: tws', 1)")
    conn.execute("INSERT INTO events (ws, src_path, id, stream, kind, src_line, raw, rev) VALUES "
                 "('tws', 'feedback/rulings/old.jsonl', 'e1', 'rulings', 'ctx_ruling', 0, '{}', 1)")
    conn.commit()
    assert load_existing(conn.cursor(), "events", "tws") == {}
    c = _commit(repo, _files([_ruling(1)]), "c1")
    assert import_commit(conn, repo, c).per_table["ctx_ruling"]["insert"] == 1


def test_invalid_ruling_rows_refused(repo, conn):  # noqa: F811
    from guji_manager.datastore.event_check import InvalidEventRefused
    from guji_manager.datastore.importer import import_commit
    bad = json.loads(_ruling(2))
    bad["actor"] = "MJ"
    c = _commit(repo, _files([_ruling(1), json.dumps(bad, ensure_ascii=False)]), "c1")
    with pytest.raises(InvalidEventRefused) as ei:
        import_commit(conn, repo, c)
    assert "evt_llm-1_000002" in str(ei.value)
    assert conn.execute("SELECT COUNT(*) FROM ctx_ruling").fetchone()[0] == 0


def test_no_u_gate_sees_ctx_ruling_rows(tmp_path):
    """册有字格身份账却没带 u 的 ctx_ruling：推库闸仍判出（闸原来只认 tbl=events）。"""
    from guji_manager.datastore.scope import scan_files
    from guji_manager.u_stamp import no_u_rows
    data = tmp_path / "data"
    (data / "feedback" / "uid").mkdir(parents=True)
    (data / "feedback" / "uid" / "vol03.jsonl").write_text("{}\n", encoding="utf-8")
    files = {"workspace.yaml": b"id: tws\n", "books/vol03.yaml": "id: vol03\n".encode(),
             "feedback/rulings/llm-1.jsonl": (_ruling(1, u=5) + "\n" + _ruling(2) + "\n").encode()}
    sc = scan_files([(k, (lambda v=v: v)) for k, v in files.items()], "tws")
    assert {r.tbl for r in sc.rows if r.src_path.startswith("feedback/rulings/") and r.tbl != "source_files"} == {"ctx_ruling"}
    got = no_u_rows(sc.rows, data)
    assert list(got) == ["evt_llm-1_000002"] and got["evt_llm-1_000002"][1] == "vol03:1:1:2"


def test_known_event_ids_looks_in_both_tables(conn):  # noqa: F811
    from guji_manager.datastore.scope import known_event_ids
    conn.execute("INSERT INTO workspaces (ws, dir, src_path, src_line, raw, rev) VALUES ('tws', 'W', 'workspace.yaml', 0, 'id: tws', 1)")
    conn.execute("INSERT INTO events (ws, src_path, id, stream, src_line, raw, rev) VALUES ('tws', 'feedback/events/a.jsonl', 'ea', 'events', 0, '{}', 1)")
    conn.execute("INSERT INTO ctx_ruling (ws, src_path, id, src_line, raw, rev) VALUES ('tws', 'feedback/rulings/a.jsonl', 'rb', 0, '{}', 1)")
    conn.commit()
    assert known_event_ids(conn.cursor(), "tws", ["ea", "rb", "zz"]) == {"ea", "rb"}


def test_ruling_void_targets_new_table():
    from guji_manager.datastore.ruling_void import check_import, kind_table
    assert kind_table("ctx_ruling") == "ctx_ruling" and kind_table("confirm") == "events"
    ok = {"per_table": {"ctx_ruling": {"delete": 2}, "list_rows": {"insert": 2}, "source_files": {"update": 1}}}
    check_import(ok, 2, 1, table="ctx_ruling")
    with pytest.raises(SystemExit):
        check_import(ok, 2, 1)                                                  # 按 events 判就不对
