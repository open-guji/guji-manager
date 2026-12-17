"""执行方守护（12-17 CV0）：有人守才领新单；没执行方就起。"""
from __future__ import annotations

import fcntl
import os
import time

from guji_manager.jobs import guard as GD


def test_guard_ok_without_stamp(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_GUARD", raising=False)
    assert GD.guard_ok() == (True, "")


def test_guard_ok_fresh_and_stale(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_GUARD", raising=False)
    GD.touch_stamp()
    assert GD.guard_ok()[0]
    old = time.time() - GD.GUARD_FRESH_S - 60
    os.utime(GD.stamp_path(), (old, old))
    ok, why = GD.guard_ok()
    assert not ok and "不领新单" in why
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_GUARD", "0")
    assert GD.guard_ok()[0]


def test_worker_alive_by_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    assert not GD.worker_alive()
    f = (tmp_path / "worker.lock").open("w")
    import subprocess
    import sys
    # 另一个进程持锁才算「有执行方」（同进程 flock 可重入）
    p = subprocess.Popen([sys.executable, "-c",
                          "import fcntl,sys,time;f=open(sys.argv[1],'w');fcntl.flock(f,fcntl.LOCK_EX);print('ok',flush=True);time.sleep(30)",
                          str(tmp_path / "worker.lock")], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ok"
        assert GD.worker_alive()
    finally:
        p.kill()
        p.wait()
    f.close()
    assert not GD.worker_alive()


def test_ensure_starts_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.setenv("GUJI_JOBS_WHO", "cc-C-7")
    started = []

    class P:
        def __init__(self, argv, **kw):
            started.append(argv)
    monkeypatch.setattr(GD.subprocess, "Popen", P)
    monkeypatch.setattr(GD.time, "sleep", lambda s: None)
    assert GD.ensure(60, say=lambda m: None) == "started"
    assert started and started[0][-3:] == ["work", "--idle", "60"]
    assert "自动起" in (tmp_path / "worker.log").read_text(encoding="utf-8")
