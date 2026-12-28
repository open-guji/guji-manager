"""整机冻结醒来：租约已过期、单退回排队且没人领走 → 本机重新领回接着跑；已被别处领走 → 照旧停手（12-17 CV0，EXE2）。"""
from __future__ import annotations

import io
import threading

import pytest

from guji_manager.jobs import d1, runner as R, store as S


@pytest.fixture()
def conn():
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    yield c
    c.close()


def _expire(conn, aid):
    conn.batch([("UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", [aid])])


def _job(conn, job, att):
    j = object.__new__(R.Job)
    j.dry, j.id, j.att, j.aid = False, job["id"], att, att["id"]
    j.stage, j.progress = "run", None
    j.log = io.StringIO()
    j.cancel = threading.Event()
    j.lease_lost = False
    j._resume_lock = threading.Lock()
    j.resumed = 0
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append(msg)
    j.db = lambda fn, *a, **kw: fn(conn, *a, **kw)
    return j


def _setup(conn, monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_WHO", "cc-C-7")
    monkeypatch.delenv("GUJI_JOBS_NO_RESUME", raising=False)
    spec = {"kind": "rerun", "book": "04", "steps": {"from": "seg", "to": "seg"}, "cv_ref": "abcdef12", "pages": "all"}
    S.submit(conn, spec, "h1", by="A20", why="测")
    job, att = S.claim(conn, "cc-C-7")
    _expire(conn, att["id"])
    assert S.reap(conn) == [(job["id"], "queued")]
    return job, att


def test_resume_when_still_queued(conn, monkeypatch):
    job, att = _setup(conn, monkeypatch)
    j = _job(conn, job, att)
    j.step("run", lambda: None)              # 步骤开跑前查租约：lost → 重新领回，不取消
    assert not j.cancel.is_set() and not j.lease_lost and j.resumed == 1
    assert j.aid != att["id"] and j.att["n"] == 2
    assert S.get(conn, job["id"])["status"] == "running"
    assert S.heartbeat(conn, j.aid) == ""
    assert any("接着跑" in m for m in j.evs)


def test_no_resume_when_taken_elsewhere(conn, monkeypatch):
    job, att = _setup(conn, monkeypatch)
    S.claim(conn, "cc-B-9", only=job["id"])   # 冻结期间别的执行方已经领走（失联转了 1000，自领领不到，派单指名领）
    j = _job(conn, job, att)
    with pytest.raises(R.Cancelled):
        j.step("push", lambda: None)
    assert j.lease_lost and j.resumed == 0


def test_no_resume_switch_is_retired(conn, monkeypatch):
    """12-28：GUJI_JOBS_NO_RESUME 已删，设了报错。"""
    job, att = _setup(conn, monkeypatch)
    monkeypatch.setenv("GUJI_JOBS_NO_RESUME", "1")
    j = _job(conn, job, att)
    with pytest.raises(SystemExit, match="GUJI_JOBS_NO_RESUME"):
        j.step("run", lambda: None)
