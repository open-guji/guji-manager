"""中心库 D1 连接垫片：Postgres 写法翻译、事务攒写＋守卫、分段提交、进度表函数（2026-11-18 迁 D1）。"""
from __future__ import annotations

import json
import re

import pytest

from guji_manager.datastore import d1conn, d1sql
from guji_manager.datastore.d1conn import Conn, SqliteBackend


def test_translate():
    q, p = d1sql.translate("SELECT id FROM events WHERE ws = %s AND id = ANY(%s) AND x::text LIKE 'a%%'", ("w", ["a", "b"]))
    assert q == "SELECT id FROM events WHERE ws = ? AND id IN (SELECT value FROM json_each(?)) AND x LIKE 'a%'"
    assert p == ["w", '["a", "b"]']
    q, _ = d1sql.translate("UPDATE progress.volume SET updated_at = now() WHERE note ILIKE %s", ["x"])
    assert q == f"UPDATE progress_volume SET updated_at = {d1sql.NOW} WHERE note LIKE ?"
    assert "'::text'" in d1sql.translate("SELECT '::text' AS s")[0]          # 字符串里的不动
    assert d1sql.translate("SELECT raw || E'\\n' FROM t")[0] == "SELECT raw || char(10) FROM t"
    assert "sqlite_master" in d1sql.translate("SELECT to_regclass(%s)", ["changes"])[0]
    for bad in ("SELECT encode(sha256(convert_to(raw, 'UTF8')), 'hex') FROM t",
                "SELECT nextval('changes_rev_seq')", "SELECT DISTINCT ON (a) a FROM t"):
        with pytest.raises(d1sql.Untranslatable):
            d1sql.translate(bad)
    assert d1sql.is_noop("LOCK TABLE changes IN EXCLUSIVE MODE")
    assert d1sql.is_write("WITH x AS (SELECT 1) DELETE FROM t") and not d1sql.is_write("SELECT 'DELETE'")


def test_transaction_buffers_and_guard_stale():
    c = Conn(SqliteBackend())
    with c.transaction():
        c.execute("INSERT INTO db_meta (key, value) VALUES (%s, %s)", ("a", "1"))
        assert c.execute("SELECT count(*) FROM db_meta").fetchone() == (0,)     # 攒着，没提交
    assert c.execute("SELECT count(*) FROM db_meta").fetchone() == (1,)
    with c.transaction():
        c.execute("INSERT INTO db_meta (key, value) VALUES ('b', '2')")
        raise d1conn.Rollback()
    assert c.execute("SELECT count(*) FROM db_meta").fetchone() == (1,)
    # 守卫：进事务后别人写了 imports → 整批不写
    with pytest.raises(d1conn.Stale):
        with c.transaction(guard=True):
            assert c.heads() == (0, 0)
            c.execute("INSERT INTO db_meta (key, value) VALUES ('c', '3')")
            c.backend.db.execute("INSERT INTO imports (import_id, source) VALUES (1, 'x')")
    assert c.execute("SELECT key FROM db_meta ORDER BY key").fetchall() == [("a",)]
    with pytest.raises(d1sql.Untranslatable):
        with c.transaction():
            c.execute("INSERT INTO db_meta (key, value) VALUES ('d', '4') RETURNING key")


def test_copy_and_chunked_groups(monkeypatch):
    monkeypatch.setattr(d1conn, "CHUNK_STMTS", 3)
    c = Conn(SqliteBackend())
    calls = []
    real = c.backend.batch
    monkeypatch.setattr(c.backend, "batch", lambda st, g=None: calls.append(len(st)) or real(st, g))
    with c.transaction():
        cur = c.cursor()
        with cur.copy("COPY db_meta (key, value) FROM STDIN") as cp:
            for i in range(5):
                cp.write_row((f"k{i}", json.dumps({"i": i})))
        c.add_group([("INSERT INTO db_meta (key, value) VALUES ('g1', 'x')", []),
                     ("INSERT INTO db_meta (key, value) VALUES ('g2', 'x')", [])])
        c.add_group([("INSERT INTO db_meta (key, value) VALUES ('g3', 'x')", [])])
    assert calls == [1, 2] or sum(calls) == 4 and max(calls) <= 3                # 一组不拆开
    assert c.execute("SELECT count(*) FROM db_meta").fetchone() == (8,)


def test_progress_functions():
    c = Conn(SqliteBackend())
    c.execute("INSERT INTO progress_section (section, title) VALUES ('jobs', '重跑任务')")
    w = c.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)",
                  ("b", "005", json.dumps({"extra": {"a": 1}, "stage": "rough"}), "A31")).fetchone()[0]
    assert sorted(w) == ["extra", "stage"]
    from guji_manager.datastore.progress import put_volume
    assert put_volume(c, "b", "005", {"stage": "fine", "extra": {"b": 2}}, "site", soft=True) == ["extra"]
    with pytest.raises(ValueError, match="不认识"):
        put_volume(c, "b", "005", {"nope": 1}, "A31")
    row = c.execute("SELECT stage, extra, field_meta FROM progress_volume").fetchone()
    assert row[0] == "rough" and row[1] == {"a": 1, "b": 2} and row[2]["stage"]["by"] == "A31"
    c.execute("SELECT progress.put_metric('', '', %s, %s, %s, NULL, '%%', %s, %s, %s::jsonb, 10)",
              ("jobs", "k.x", "重跑", "A30", "t", json.dumps({"t": 1})))
    assert c.execute("SELECT unit, detail, sort FROM progress_metric").fetchone() == ("%", {"t": 1}, 10)


def test_http_token_fallback_on_401(monkeypatch):
    """GUJI_DATA_TOKEN 是占位值（401）时换 GUJI_DATA_TOKEN_PROD；写也只在 401 时重发（什么都没写）。"""
    import io
    import urllib.error
    import urllib.request
    monkeypatch.setenv("GUJI_DATA_TOKEN", "placeholder")
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "prod")
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    seen = []

    def fake(req, context=None, timeout=None):
        tok = req.headers["Authorization"].split()[1]
        seen.append(tok)
        if tok != "prod":
            raise urllib.error.HTTPError(req.full_url, 401, "x", {}, io.BytesIO(b'{"error":"unauthorized"}'))
        return io.BytesIO(json.dumps({"results": [], "rev": 1, "import_id": 0}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    b = d1conn.HttpBackend("main")
    assert b.batch([("DELETE FROM db_meta WHERE key = ?", ["x"])]) == ([], (1, 0))
    assert seen == ["placeholder", "prod"]
    b.batch([("DELETE FROM db_meta WHERE key = ?", ["x"])])
    assert seen[-1] == "prod" and len(seen) == 3                 # 之后直接用好的那把


def _fake_http(monkeypatch, script):
    """script(body) → (状态码, json)；记下每次请求体。"""
    import io
    import urllib.error
    import urllib.request
    monkeypatch.setenv("GUJI_DATA_TOKEN", "prod")
    monkeypatch.setattr(d1conn.time, "sleep", lambda s: None)
    seen = []

    def fake(req, context=None, timeout=None):
        body = json.loads(req.data)
        seen.append(body)
        code, j = script(body)
        if code != 200:
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(json.dumps(j).encode()))
        return io.BytesIO(json.dumps(j).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return d1conn.HttpBackend("main"), seen


def _heads(rev, imp):
    return 200, {"columns": ["a", "b"], "rows": [[rev, imp]]}


def test_http_guarded_batch_retries_when_heads_unchanged(monkeypatch):
    """带守卫的写遇 5xx：库版本没动就带同一守卫重发（12-01 D1 随机 5xx）。"""
    fails = [2]

    def script(body):
        if "query" in body:
            return _heads(10, 3)
        if fails[0]:
            fails[0] -= 1
            return 500, {"error": "internal"}
        return 200, {"results": [], "rev": 11, "import_id": 4}
    b, seen = _fake_http(monkeypatch, script)
    assert b.batch([("DELETE FROM db_meta WHERE key = ?", ["x"])], (10, 3)) == ([], (11, 4))
    writes = [s for s in seen if "batch" in s]
    assert len(writes) == 3 and all(w["guard"] == {"rev": 10, "import_id": 3} for w in writes)


def test_http_guarded_batch_no_retry_when_heads_moved(monkeypatch):
    """5xx 后库版本动了（可能是自己这段已提交）：不重发，照旧报错交调用方重跑差分。"""
    def script(body):
        if "query" in body:
            return _heads(11, 4)
        return 500, {"error": "internal"}
    b, seen = _fake_http(monkeypatch, script)
    with pytest.raises(d1conn.OperationalError):
        b.batch([("DELETE FROM db_meta WHERE key = ?", ["x"])], (10, 3))
    assert sum("batch" in s for s in seen) == 1


def test_http_unguarded_batch_not_retried(monkeypatch):
    b, seen = _fake_http(monkeypatch, lambda body: (500, {"error": "internal"}))
    with pytest.raises(d1conn.OperationalError):
        b.batch([("DELETE FROM db_meta WHERE key = ?", ["x"])])
    assert len(seen) == 1


def test_http_read_retries_six_times(monkeypatch):
    b, seen = _fake_http(monkeypatch, lambda body: (503, {"error": "overloaded"}))
    with pytest.raises(d1conn.OperationalError):
        b.read("SELECT 1", [])
    assert len(seen) == d1conn.RETRY_TRIES == 6


def _too_large_server(total, cap):
    """假 Worker：一次回的行数超过 cap 就 413；套过 LIMIT/OFFSET 的按窗口回。"""
    def script(body):
        sql = body["query"]["sql"]
        m = re.search(r"LIMIT (\d+) OFFSET (\d+)$", sql)
        n, off = (int(m.group(1)), int(m.group(2))) if m else (total, 0)
        rows = [[i] for i in range(off, min(off + n, total))]
        if len(rows) > cap:
            return 413, {"error": "result_too_large", "message": "too big"}
        return 200, {"columns": ["i"], "rows": rows}
    return script


def test_http_read_splits_oversized_result(monkeypatch):
    b, seen = _fake_http(monkeypatch, _too_large_server(total=700, cap=100))
    cols, rows = b.read("SELECT i FROM t ORDER BY i; ", [])
    assert cols == ["i"] and rows == [(i,) for i in range(700)]
    assert seen[1]["query"]["sql"].startswith("SELECT * FROM (\nSELECT i FROM t ORDER BY i\n)")


def test_http_read_too_large_single_row_or_non_select_still_raises(monkeypatch):
    b, _ = _fake_http(monkeypatch, _too_large_server(total=3, cap=0))
    with pytest.raises(d1conn.ResultTooLarge):
        b.read("SELECT i FROM t", [])
    b, seen = _fake_http(monkeypatch, lambda body: (413, {"error": "result_too_large"}))
    with pytest.raises(d1conn.ResultTooLarge):
        b.read("PRAGMA table_info(t)", [])
    assert len(seen) == 1


def test_char_track_query_splits_oversized_result(monkeypatch):
    from guji_manager import char_track
    _, seen = _fake_http(monkeypatch, _too_large_server(total=250, cap=100))
    assert char_track._http_query("SELECT i FROM t") == [[i] for i in range(250)]
    assert len(seen) > 2
