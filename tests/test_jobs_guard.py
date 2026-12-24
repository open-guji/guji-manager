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


def test_guard_expires_stamp_on_exit(tmp_path, monkeypatch):
    """收工立刻让 stamp 失效（#31036：守满后 120 秒内又领了单、会话已收工被回收）；异常退出也一样。"""
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_GUARD", raising=False)
    monkeypatch.setattr(GD, "ensure", lambda *a, **k: "running")
    monkeypatch.setattr(GD, "STAMP_EVERY_S", 0.01)
    GD.guard(0.0003, 1, say=lambda m: None)           # 守约 ~0.02 秒
    ok, why = GD.guard_ok()
    assert not ok and "不领新单" in why
    GD.touch_stamp()
    assert GD.guard_ok()[0]

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(GD, "ensure", boom)
    try:
        GD.guard(1, 1, say=lambda m: None)
    except RuntimeError:
        pass
    assert not GD.guard_ok()[0]


def test_require_stamp_by_worker_name(tmp_path, monkeypatch):
    """GUJI_JOBS_REQUIRE_STAMP 命中执行方名时，没有 stamp 也不领（cc-C 自领机；派单机、服务器不受影响）；没设＝老规矩。"""
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_GUARD", raising=False)
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_STAMP", "")
    assert GD.guard_ok(worker="cc-C-4") == (True, "")                   # 显式空串＝关
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_STAMP", r"^cc-C-\d+$")
    ok, why = GD.guard_ok(worker="cc-C-4")
    assert not ok and "没有 guard.stamp" in why
    assert GD.guard_ok(worker="cc-B-9")[0] and GD.guard_ok(worker="srv-gcp-1")[0] and GD.guard_ok()[0]
    GD.touch_stamp()
    assert GD.guard_ok(worker="cc-C-4")[0]                              # 有新鲜 stamp 照领
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_GUARD", "0")
    os.unlink(GD.stamp_path())
    assert GD.guard_ok(worker="cc-C-4")[0]                              # 总开关关掉
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_GUARD", "1")
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_STAMP", "[坏正则")
    assert GD.guard_ok(worker="cc-C-4")[0]                              # 坏正则不误伤


def test_stamp_with_dead_pid_blocks(tmp_path, monkeypatch):
    """guard 被 SIGKILL：stamp 还新鲜但 pid 不在 → 不领单。"""
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_GUARD", raising=False)
    import subprocess
    p = subprocess.Popen(["true"])
    p.wait()
    GD.stamp_path().write_text(f"{time.time():.0f} pid {p.pid}\n", encoding="utf-8")
    ok, why = GD.guard_ok()
    assert not ok and "guard 进程已不在" in why
    GD.touch_stamp()                                  # 本进程在
    assert GD.guard_ok()[0]


def test_sigterm_expires_stamp(tmp_path):
    """真起一个 guard 进程，发 SIGTERM：stamp 立刻过期，不留空档。"""
    import signal
    import subprocess
    import sys
    env = {**os.environ, "GUJI_JOBS_HOME": str(tmp_path)}
    code = ("from guji_manager.jobs import guard as G\n"
            "G.ensure = lambda *a, **k: 'running'\n"
            "G.guard(minutes=5, say=lambda *a: None)\n")
    p = subprocess.Popen([sys.executable, "-c", code], env=env)
    stamp = tmp_path / "guard.stamp"
    for _ in range(100):
        if stamp.exists():
            break
        time.sleep(0.1)
    time.sleep(0.3)
    assert time.time() - stamp.stat().st_mtime < 30
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=20)
    assert time.time() - stamp.stat().st_mtime > GD.GUARD_FRESH_S
    os.environ["GUJI_JOBS_HOME"] = str(tmp_path)
    try:
        assert not GD.guard_ok()[0]
    finally:
        os.environ.pop("GUJI_JOBS_HOME", None)


def test_default_require_stamp_cc_c_only(tmp_path, monkeypatch):
    """缺省：cc-C 自领机没 stamp 不领；cc-B、srv 不受影响；空串关闭。派单（run-one，only 有值）不经 guard_ok。"""
    monkeypatch.setenv("GUJI_JOBS_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_GUARD", raising=False)
    monkeypatch.delenv("GUJI_JOBS_REQUIRE_STAMP", raising=False)
    assert GD.guard_ok(worker="cc-C-14")[0]                 # 缺省关（用户答复前）
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_STAMP", r"^cc-C-\d+$")
    assert not GD.guard_ok(worker="cc-C-14")[0]
    assert GD.guard_ok(worker="cc-B-9")[0]
    assert GD.guard_ok(worker="srv-1")[0]
    monkeypatch.setenv("GUJI_JOBS_REQUIRE_STAMP", "")
    assert GD.guard_ok(worker="cc-C-14")[0]


def test_run_one_skips_guard_check():
    """派单机（cc-C-1 等不跑 guard）的 run-one：runner 里 guard_ok 只在 not (once or only or dry) 时才查。"""
    import inspect
    from guji_manager.jobs import runner as R
    src = inspect.getsource(R.work)
    i = src.index("GD.guard_ok")
    assert "not (once or only or dry)" in src[max(0, i - 400):i]
