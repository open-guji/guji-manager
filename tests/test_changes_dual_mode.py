"""changes 按工作区分表：旧单表／分表两种模式下，导入、库版本、守卫、读账、历史、备份都对（本机 SQLite，同 Worker 语义）。"""
from __future__ import annotations

import json

import pytest

from guji_manager.datastore.changes_tables import MODE_KEY, CUTOVER_KEY, REV_HEAD_KEY, changes_table
from guji_manager.datastore.d1conn import Conn, SqliteBackend, Stale


def _conn(per_ws: bool, cutover: int | None = None):
    c = Conn(SqliteBackend())
    if per_ws:
        c.cursor().execute("INSERT INTO db_meta (key, value) VALUES (%s, %s)", (MODE_KEY, "per_ws"))
        if cutover is not None:
            c.cursor().execute("INSERT INTO db_meta (key, value) VALUES (%s, %s)", (CUTOVER_KEY, str(cutover)))
    return c


def _scan(ws="a", n=3, tag="x"):
    from guji_manager.datastore.scope import scan_files
    ev = "".join(json.dumps({"id": f"e{i}", "at": "2026-12-01T00:00:00Z", "t": tag}) + "\n" for i in range(n))
    return scan_files([("workspace.yaml", lambda: f"id: {ws}\nn: {n}\n".encode()),
                       ("notes/a.txt", lambda: ev.encode())], ws)


@pytest.mark.parametrize("per_ws", [False, True])
def test_import_records_changes_in_right_place(per_ws):
    from guji_manager.datastore.importer import import_scans
    c = _conn(per_ws)
    rep = import_scans(c, [_scan("a")], label="t1")
    assert rep.rev_to > rep.rev_from
    assert c.heads()[0] == rep.rev_to                       # 库版本：旧模式 max(changes.rev)，新模式计数行
    legacy = c.cursor(); legacy.execute("SELECT count(*) FROM changes"); n_legacy = legacy.fetchone()[0]
    if per_ws:
        assert n_legacy == 0
        t = changes_table("a")
        cur = c.cursor(); cur.execute(f"SELECT count(*), max(rev) FROM {t}")
        n, mx = cur.fetchone()
        assert n > 0 and mx == rep.rev_to
        cur.execute("SELECT value FROM db_meta WHERE key = %s", (REV_HEAD_KEY,))
        assert int(cur.fetchone()[0]) == rep.rev_to
    else:
        assert n_legacy > 0
    # 两种模式读法一致
    assert c.changes_query("a", "count(*)")[0][0] > 0
    assert c.changes_since("a", 0) is True
    assert c.changes_since("a", rep.rev_to) is False
    assert c.changes_since("other", 0) is False


@pytest.mark.parametrize("per_ws", [False, True])
def test_second_import_continues_rev_and_stale_guard(per_ws):
    from guji_manager.datastore.importer import import_scans
    c = _conn(per_ws)
    r1 = import_scans(c, [_scan("a")], label="t1")
    r2 = import_scans(c, [_scan("b")], label="t2")          # 另一个工作区：rev 全局递增
    assert r2.rev_from == r1.rev_to and r2.rev_to > r1.rev_to
    r3 = import_scans(c, [_scan("a", n=5)], label="t3")     # 只改 a：差分
    assert r3.rev_from == r2.rev_to and r3.rev_to > r2.rev_to
    # 守卫：别人在我读之后写过 → Stale
    heads = c.heads()
    import_scans(c, [_scan("b", n=4)], label="t4")
    with pytest.raises(Stale):
        c.backend.batch([("SELECT 1", [])], guard=heads)


def test_per_ws_isolated_tables_and_reads():
    from guji_manager.datastore.importer import import_scans
    c = _conn(True)
    import_scans(c, [_scan("a"), _scan("b")], label="t")
    ta, tb = changes_table("a"), changes_table("b")
    cur = c.cursor()
    cur.execute(f"SELECT DISTINCT ws FROM {ta}"); assert [r[0] for r in cur.fetchall()] == ["a"]
    cur.execute(f"SELECT DISTINCT ws FROM {tb}"); assert [r[0] for r in cur.fetchall()] == ["b"]
    assert sorted(c.changes_tables_list()) == sorted([ta, tb])
    assert c.changes_source("nobody") is None and c.changes_query("nobody", "1") == []


def test_cutover_rule_and_legacy_still_readable():
    from guji_manager.datastore.importer import import_scans
    c = _conn(False)
    r1 = import_scans(c, [_scan("a")], label="old")          # 旧模式写
    cur = c.cursor()
    cur.execute("INSERT INTO db_meta (key, value) VALUES (%s, %s)", (MODE_KEY, "per_ws"))
    cur.execute("INSERT INTO db_meta (key, value) VALUES (%s, %s)", (CUTOVER_KEY, str(r1.rev_to)))
    cur.execute("INSERT INTO db_meta (key, value) VALUES (%s, %s)", (REV_HEAD_KEY, str(r1.rev_to)))
    c2 = Conn(c.backend)                                      # 新连接重新读模式
    assert c2.changes_per_ws() and c2.changes_cutover() == r1.rev_to
    assert c2.changes_since("a", r1.rev_from) is True         # 基线早于切换点：当作有改动，整拉
    assert c2.changes_any("a") is True                        # 冻结的旧账里有
    r2 = import_scans(c2, [_scan("a", n=6)], label="new")
    assert r2.rev_from == r1.rev_to
    assert c2.changes_since("a", r1.rev_to) is True
    assert c2.changes_since("a", r2.rev_to) is False
    # 读历史：旧账＋分表一起
    from guji_manager.recompute import triggers
    assert triggers.head_rev(c2, "a") == r2.rev_to


def test_sqlsource_changes_rows_both_modes():
    from guji_manager.datastore.importer import import_scans
    from guji_manager.datastore.sqlsource import SqlSource
    for per_ws in (False, True):
        c = _conn(per_ws)
        r = import_scans(c, [_scan("a")], label="t")
        src = SqlSource(c)
        rows = list(src.rows("changes", "a", cols=("tbl", "pk", "rev"), tbl=["source_files"], since_rev=0))
        assert rows and all(x["tbl"] == "source_files" for x in rows)
        assert src.status() == r.rev_to
        assert src.changes_since("a", r.rev_to) == 0 and src.changes_since("a", 0, 5) > 0


def test_backup_roundtrip_with_per_ws_tables():
    from guji_manager.datastore import backup
    from guji_manager.datastore.importer import import_scans
    c = _conn(True)
    import_scans(c, [_scan("a"), _scan("b")], label="t")
    files, man = backup.dump(c)
    try:
        assert changes_table("a") in man["tables"] and changes_table("b") in man["tables"]
        assert man["consistent"]
    finally:
        backup.cleanup(files)


def test_history_per_ws():
    from guji_manager.datastore.history import file_history
    from guji_manager.datastore.importer import import_scans
    c = _conn(True)
    import_scans(c, [_scan("a")], label="t1")
    import_scans(c, [_scan("a", n=5)], label="t2")
    res = file_history(c, "a", ["workspace.yaml"], tables=("source_files",))
    assert len(res["files"]["workspace.yaml"]) >= 2
