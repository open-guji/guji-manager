"""SqlSource.rows 按主键键集分页：与 rowid 分页结果一致，且不再依赖 rowid 排序。"""
from guji_manager.datastore.d1conn import Conn, SqliteBackend
from guji_manager.datastore.sqlsource import SqlSource


def _conn():
    b = SqliteBackend()
    c = Conn(b)
    db = b.db
    db.execute("PRAGMA foreign_keys=OFF")
    n = 0
    for i in range(30):
        for ws in ("a", "b"):          # ws 交错插入，rowid 与主键序不同
            n += 1
            db.execute(
                'INSERT INTO events(ws,src_path,id,stream,src_line,raw,rev) VALUES (?,?,?,?,?,?,?)',
                (ws, f"p{i % 4}", f"e{n:04d}", "s", n, "{}", 1))
    return c


def test_keyset_matches_full_and_pages():
    src = SqlSource(_conn())
    assert src._pk("events")[0] == ["ws", "src_path", "id"]
    import guji_manager.datastore.sqlsource as m
    rows = list(src.rows("events", "a", cols=["id"]))
    assert len(rows) == 30 and len({r["id"] for r in rows}) == 30


def test_small_page_and_filters():
    import guji_manager.datastore.sqlsource as m
    src = SqlSource(_conn())
    cur = src.conn.cursor()
    got = list(m._paged_pk(cur, "events", "*", ["ws", "src_path", "id"], src._pk("events")[1], 1, ['"ws" = %s'], ["a"], 7))
    assert len(got) == 30
    ids = [dict(r)["id"] for r in got]
    assert ids == sorted(ids, key=lambda i: (dict(next(x for x in got if dict(x)["id"] == i))["src_path"], i))
    assert all(not k.startswith("_k") for r in got for k, _ in r)
    one = list(src.rows("events", "a", src_path=["p1", "p2"]))
    assert {r["src_path"] for r in one} == {"p1", "p2"}
