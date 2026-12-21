"""bench 拉中心库到自己的一次性副本时带 --force（#18736 汉书 workspace.yaml 本地改动整单缺资源）。"""
import subprocess
from pathlib import Path

from guji_manager.bench import resources as R


def _run(monkeypatch, tmp_path, dh):
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, "{}", "")
    monkeypatch.setattr(R.subprocess, "run", fake)
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: {"ws": "x", "branch": "main"})
    monkeypatch.setattr("guji_manager._cv.data_home", lambda: tmp_path / "home")
    R.central(tmp_path / "ws", dh, glyph=False)
    return seen["cmd"]


def test_bench_copy_pulls_with_force(monkeypatch, tmp_path):
    assert "--force" in _run(monkeypatch, tmp_path, tmp_path / "bench-dh")


def test_own_home_no_force(monkeypatch, tmp_path):
    assert "--force" not in _run(monkeypatch, tmp_path, tmp_path / "home")


def test_exp_branch_dir_escaped(monkeypatch, tmp_path):
    """实验分支名带 /：数据目录按 cv central_data_dir 转成 __（12-04 CV3 exp/GUJI-783 书配置判缺）。"""
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: {"ws": "x", "branch": "exp/GUJI-1"})
    monkeypatch.setattr("guji_manager._cv.data_home", lambda: tmp_path / "home")
    (tmp_path / "home" / "exp__GUJI-1" / "x").mkdir(parents=True)
    info = {}
    d = R.central(tmp_path / "ws", tmp_path / "bench-dh", glyph=False, info=info)
    assert d == tmp_path / "bench-dh" / "exp__GUJI-1" / "x"
    assert info["home_copy"] == str(tmp_path / "home" / "exp__GUJI-1" / "x")
    assert R.branch_data_dir(tmp_path, {"ws": "x"}) == tmp_path / "main" / "x"


def _setup(monkeypatch, tmp_path, fake):
    monkeypatch.setattr(R.subprocess, "run", fake)
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: {"ws": "x", "branch": "main"})
    monkeypatch.setattr("guji_manager._cv.data_home", lambda: tmp_path / "home")


def test_killed_pull_leaves_marker_and_next_start_cleans(monkeypatch, tmp_path, capsys):
    """B7：拉库中途被杀留 .pulling 标记；下次启动见标记就清脏副本并提示，不再 FileNotFoundError。"""
    dh = tmp_path / "bench-dh"
    bd = dh / "main" / "x"
    (bd / "books").mkdir(parents=True)
    (bd / "books" / "half.yaml").write_text("x")
    (dh / ".pulling-main-x").write_text(str(_dead_pid()))
    _setup(monkeypatch, tmp_path, lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
    info = {}
    R.central(tmp_path / "ws", dh, glyph=False, info=info)
    assert not bd.exists() and "dirty_copy_cleaned" in info
    assert "已清掉重拉" in capsys.readouterr().err
    assert not (dh / ".pulling-main-x").exists()          # 成功后撤标记


def test_filenotfound_cleans_and_retries_once(monkeypatch, tmp_path):
    dh = tmp_path / "bench-dh"
    bd = dh / "main" / "x"
    bd.mkdir(parents=True)
    calls = []

    def fake(cmd, **kw):
        calls.append(1)
        if len(calls) == 1:
            return subprocess.CompletedProcess(cmd, 1, "", "FileNotFoundError: books/1.yaml")
        return subprocess.CompletedProcess(cmd, 0, "{}", "")
    _setup(monkeypatch, tmp_path, fake)
    R.central(tmp_path / "ws", dh, glyph=False)
    assert len(calls) == 2 and not bd.exists()


def test_own_home_never_cleaned(monkeypatch, tmp_path):
    home = tmp_path / "home"
    bd = home / "main" / "x"
    bd.mkdir(parents=True)
    _setup(monkeypatch, tmp_path, lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "FileNotFoundError: a"))
    import pytest
    with pytest.raises(R.Missing):
        R.central(tmp_path / "ws", home, glyph=False)
    assert bd.exists()


def test_live_pid_marker_not_cleaned(monkeypatch, tmp_path):
    """GM2 审：标记主人（同主机）还活着就不清、报错，不踩别人正在拉的副本。"""
    import os, socket, pytest
    dh = tmp_path / "bench-dh"
    bd = dh / "main" / "x"
    bd.mkdir(parents=True)
    (dh / ".pulling-main-x").write_text(f"{socket.gethostname()}:{os.getppid()}")   # 父进程必活
    _setup(monkeypatch, tmp_path, lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
    with pytest.raises(R.Missing):
        R.central(tmp_path / "ws", dh, glyph=False)
    assert bd.exists()


def test_dead_pid_marker_cleaned_and_same_host_rule(monkeypatch, tmp_path):
    import socket
    dh = tmp_path / "bench-dh"
    bd = dh / "main" / "x"
    bd.mkdir(parents=True)
    (dh / ".pulling-main-x").write_text(f"{socket.gethostname()}:{_dead_pid()}")
    _setup(monkeypatch, tmp_path, lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
    info = {}
    R.central(tmp_path / "ws", dh, glyph=False, info=info)
    assert "dirty_copy_cleaned" in info
    assert R._mark_state(_w(tmp_path, "otherhost:1")) == "foreign"
    assert R._mark_state(_w(tmp_path, str(_dead_pid()))) in ("dead", "alive")        # 老格式按同主机


def test_foreign_host_marker_not_cleaned(monkeypatch, tmp_path):
    dh = tmp_path / "bench-dh"
    bd = dh / "main" / "x"
    bd.mkdir(parents=True)
    (dh / ".pulling-main-x").write_text("some-other-host:1")
    _setup(monkeypatch, tmp_path, lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
    info = {}
    R.central(tmp_path / "ws", dh, glyph=False, info=info)
    assert bd.exists() and "dirty_copy_cleaned" not in info


def _w(tmp_path, txt):
    f = tmp_path / "m"
    f.write_text(txt)
    return f


def _dead_pid() -> int:
    """起个子进程、等它退出，取它的 pid（刚退出的 pid 不会马上被复用）。"""
    import subprocess as sp, sys
    p = sp.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_mark_state_oserror_mapping(monkeypatch, tmp_path):
    """Windows 上对不存在的 pid os.kill 抛 OSError(EINVAL)；EPERM＝活着；其它 errno 保守当活着。"""
    import errno, os, socket
    f = _w(tmp_path, f"{socket.gethostname()}:999999")
    for en, want in ((errno.ESRCH, "dead"), (errno.EINVAL, "dead"), (errno.EPERM, "alive"), (errno.EIO, "alive")):
        def boom(pid, sig, en=en):
            raise OSError(en, "x")
        monkeypatch.setattr(R.os, "kill", boom)
        assert R._mark_state(f) == want, en
    monkeypatch.setattr(R.os, "kill", lambda pid, sig: (_ for _ in ()).throw(OverflowError()))
    assert R._mark_state(f) == "dead"
    monkeypatch.setattr(R.os, "kill", lambda pid, sig: None)
    assert R._mark_state(f) == "alive"


def test_mark_state_dead_real_pid(tmp_path):
    import socket
    assert R._mark_state(_w(tmp_path, f"{socket.gethostname()}:{_dead_pid()}")) == "dead"


def test_old_alive_marker_treated_as_dead(tmp_path):
    """标记老过 PULL_MARK_STALE_MIN 分钟：就算 pid 还活着也当死（失联后孤儿进程，12-21 #30139）。"""
    import os
    import socket
    import time
    m = tmp_path / ".pulling-main-x"
    m.write_text(f"{socket.gethostname()}:{os.getppid()}")      # 父进程一定活着
    assert R._mark_state(m) == "alive"
    old = time.time() - (R.PULL_MARK_STALE_MIN + 5) * 60
    os.utime(m, (old, old))
    assert R._mark_state(m) == "dead"
