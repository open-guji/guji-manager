from datetime import datetime, timedelta, timezone

import pytest

from guji_manager.jobs import cold_dirs as C


@pytest.fixture()
def env(tmp_path, monkeypatch):
    root = tmp_path / "tmp"
    root.mkdir()
    monkeypatch.setattr(C, "roots", lambda: [root])
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(C.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    C._checked.clear()
    return root


def _mk(root, name, job, files=("glyph_pin/x.bin", "run.json", "run.log")):
    d = root / name
    for f in files:
        p = d / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 10)
    if job is not None:
        C.mark(d, job)
    return d


def _ago(h):
    return (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat()


def test_succeeded_cleaned_and_logs_kept(env, tmp_path):
    d = _mk(env, "guji-cold-v35-010", 1)
    freed = C.clean(lambda i: {"status": "succeeded"}, say=lambda *_: None)
    assert freed > 0 and not d.exists()
    keep = tmp_path / "home" / "guji-cold-keep" / "guji-cold-v35-010"
    assert (keep / "run.json").exists() and (keep / "run.log").exists() and not (keep / "x.bin").exists()


def test_running_unknown_unmarked_not_touched(env):
    a = _mk(env, "guji-cold-a", 1)
    b = _mk(env, "guji-cold-b", 2)
    c = _mk(env, "guji-cold-c", None)                     # 没标记
    d = _mk(env, "other-dir", 3)                          # 不是 guji-cold-*
    jobs = {1: {"status": "running"}, 2: None, 3: {"status": "succeeded"}}
    C.clean(lambda i: jobs.get(i), say=lambda *_: None)
    assert a.exists() and b.exists() and c.exists() and d.exists()


def test_failed_kept_48h_then_cleaned(env):
    young = _mk(env, "guji-cold-y", 1)
    old = _mk(env, "guji-cold-o", 2)
    jobs = {1: {"status": "failed", "finished_at": _ago(10)}, 2: {"status": "failed", "finished_at": _ago(50)}}
    C.clean(lambda i: jobs[i], say=lambda *_: None)
    assert young.exists() and not old.exists()


def test_pressure_cleans_failed_oldest_first_and_stops(env):
    import os
    a = _mk(env, "guji-cold-a", 1)
    b = _mk(env, "guji-cold-b", 2)
    os.utime(a, (1, 1))                                   # a 更旧
    jobs = {1: {"status": "failed", "finished_at": _ago(1)}, 2: {"status": "failed", "finished_at": _ago(1)}}
    C.PRESSURE_GB, old = 15.0, C.PRESSURE_GB
    try:
        # 盘紧且清完一个就够（free 14.9999 GiB + 释放字节折算后 ≥ 15）：只清最旧的
        freed = C.clean(lambda i: jobs[i], say=lambda *_: None, free_gb=14.99999999)
    finally:
        C.PRESSURE_GB = old
    assert freed > 0 and not a.exists() and b.exists()


def test_checked_throttle(env):
    d = _mk(env, "guji-cold-t", 1)
    calls = []
    C.clean(lambda i: calls.append(i) or {"status": "running"}, say=lambda *_: None)
    C.clean(lambda i: calls.append(i) or {"status": "succeeded"}, say=lambda *_: None)    # 5 分钟内不再问
    assert calls == [1] and d.exists()


def test_mark_only_for_cold_dirs(tmp_path):
    assert C.mark(tmp_path / "x", 1) is False
    assert C.mark(tmp_path / "guji-cold-z", 1) is True and (tmp_path / "guji-cold-z" / C.MARK).exists()
