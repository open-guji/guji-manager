"""中心库副本 glyph.db 重建后换名：Windows WinError 32 有限重试（12-15 史記 743MB 库）。"""
import os

import pytest

from guji_manager.ops import central_glyph as CG


def _winerr(code):
    e = PermissionError(13, "busy")
    e.winerror = code
    return e


def test_retries_then_succeeds(tmp_path, monkeypatch):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_text("new")
    calls, slept = [], []
    real = os.replace

    def flaky(s, d):
        calls.append(1)
        if len(calls) < 3:
            raise _winerr(32)
        real(s, d)
    monkeypatch.setattr(CG.os, "replace", flaky)
    CG.replace_with_retry(src, dst, sleep=slept.append)
    assert dst.read_text() == "new" and len(calls) == 3
    assert slept == [0.5, 1.0]


def test_gives_up_after_tries(tmp_path, monkeypatch):
    calls = []

    def busy(s, d):
        calls.append(1)
        raise _winerr(32)
    monkeypatch.setattr(CG.os, "replace", busy)
    with pytest.raises(PermissionError):
        CG.replace_with_retry("x", "y", tries=4, sleep=lambda s: None)
    assert len(calls) == 4


def test_other_errors_not_retried(monkeypatch):
    calls = []

    def boom(s, d):
        calls.append(1)
        raise FileNotFoundError(2, "nope")
    monkeypatch.setattr(CG.os, "replace", boom)
    with pytest.raises(FileNotFoundError):
        CG.replace_with_retry("x", "y", sleep=lambda s: None)
    assert len(calls) == 1


def test_gc_collects_dangling_sqlite_conn(tmp_path):
    import sqlite3
    src, dst = tmp_path / "a.db", tmp_path / "b.db"
    c = sqlite3.connect(src)
    c.execute("create table t(x)")
    c.commit()
    del c
    CG.replace_with_retry(src, dst)
    assert dst.exists() and not src.exists()
