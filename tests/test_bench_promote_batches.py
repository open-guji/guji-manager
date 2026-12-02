"""整批升基线分批写、单批失败只重试该批、全部写完才落完成标记（CV0 12-01：D1 overloaded 让整批回滚）。"""
import pytest

from guji_manager.bench import baseline as BL
from guji_manager.bench import publish as P
from guji_manager.datastore import d1conn


def _d(book, v=0.9):
    return {"bench": "t-fake", "book": book, "status": "ok", "primary": {"name": "acc", "value": v}, "n": 3,
            "vols": ["01"], "env": {"cv": "0.10.15.dev1+gabc", "cv_git": f"git-{book}"}, "guards": []}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp_path / "c.db"))
    return d1conn.connect()


def test_batches_retry_only_failed_batch_and_mark_done(conn):
    items = [(_d(f"b{i}"), 100 + i) for i in range(5)]
    real, calls = conn.backend.batch, []

    def flaky(stmts, guard=None):
        calls.append(len(stmts))
        if len(calls) == 4:                                  # 第 2 批第一次：overloaded
            raise d1conn.OperationalError("中心库 503 overloaded")
        return real(stmts, guard)
    conn.backend.batch = flaky
    slept = []
    got = P.promote_many(items, "0.10.15", tag_tree="T", conn=conn, batch=2, sleep=slept.append)
    assert [j for j, _, _ in got] == [100, 101, 102, 103, 104] and len(slept) == 1
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM bench_runs WHERE baseline = 1 AND cv = %s", ("0.10.15",))
    assert cur.fetchall()[0][0] == 5
    cur.execute('SELECT "status", "n", "tag_tree" FROM bench_baseline_sets WHERE "version" = %s', ("0.10.15",))
    assert cur.fetchall()[0] == ("done", 5, "T")
    assert BL.find("t-fake", "b3", "0.10.16.dev1+g1", conn=conn)["cv"] == "0.10.15"
    # 重放同一批（中途失败后整条命令重跑）：不重复写、note 不重复追加
    P.promote_many(items[:2], "0.10.15", conn=conn, batch=2, sleep=slept.append)
    cur.execute("SELECT count(*) FROM bench_runs")
    assert cur.fetchall()[0][0] == 5


def test_half_written_version_not_used_as_baseline(conn):
    P.promote_many([(_d("bk", 0.8), 1)], "0.10.14", conn=conn, sleep=lambda s: None)
    real = conn.backend.batch
    n = {"k": 0}

    def dead(stmts, guard=None):
        n["k"] += 1
        if n["k"] >= 4:                                      # 标记 writing、建表之后，第 2 批起一直失败
            raise d1conn.OperationalError("中心库 503 overloaded")
        return real(stmts, guard)
    conn.backend.batch = dead
    with pytest.raises(d1conn.OperationalError):
        P.promote_many([(_d("bk", 0.9), 2), (_d("bk2"), 3), (_d("bk3"), 4)], "0.10.15", conn=conn, batch=1,
                       sleep=lambda s: None)
    conn.backend.batch = real
    assert P.incomplete_versions(conn) == {"0.10.15"}
    got = BL.find("t-fake", "bk", "0.10.16.dev1+g1", conn=conn)
    assert got["cv"] == "0.10.14"                           # 0.10.15 只写了半批：护栏退回上一完整版
