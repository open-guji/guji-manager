import sqlite3

from guji_manager import heartbeat as H
from guji_manager.jobs.d1 import JobsConn, _SqliteBackend


def _conn():
    c = JobsConn(_SqliteBackend(":memory:"))
    c.execute("CREATE TABLE job_heartbeat (id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL, ran_at TEXT NOT NULL, "
              "host TEXT, version TEXT, summary TEXT)")
    return c


def test_writes_one_row_even_when_closed_zero():
    c = _conn()
    assert H.heartbeat("pending-settle", "关 0 张、留 25 张", conn=c) is True
    rows = c.execute("SELECT task, summary, version FROM job_heartbeat").fetchall()
    assert len(rows) == 1 and rows[0][0] == "pending-settle" and rows[0][1] == "关 0 张、留 25 张" and rows[0][2]


def test_dry_run_is_marked():
    c = _conn()
    H.heartbeat("pending-settle", "关 0 张", dry_run=True, conn=c)
    assert c.execute("SELECT summary FROM job_heartbeat").fetchall()[0][0].startswith("干跑：")


def test_failure_never_raises(capsys):
    class Boom:
        def execute(self, *a, **k):
            raise RuntimeError("表不存在")
    assert H.heartbeat("x", "y", conn=Boom()) is False
    assert "不影响任务" in capsys.readouterr().err


def test_no_token_does_not_exit(monkeypatch, capsys):
    monkeypatch.setattr("guji_manager.jobs.d1.connect", lambda *a, **k: (_ for _ in ()).throw(SystemExit("要令牌")))
    assert H.heartbeat("x", "y") is False
    assert "要令牌" in capsys.readouterr().err         # 缺令牌也要有一行告警
