# -*- coding: utf-8 -*-
"""db push/sync 写前读写库锁（GM4 12-06）：缺省只提醒、ENFORCE 硬拦、持锁人放行、读不到锁不拦。"""
import importlib.util
from pathlib import Path

import pytest

from guji_manager import cli_db


def _vg(monkeypatch, text):
    path = Path(cli_db.__file__).resolve().parents[1] / "scripts" / "vol_gate.py"
    spec = importlib.util.spec_from_file_location("vol_gate", path)
    vg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vg)
    monkeypatch.setattr(vg, "fetch_lock", lambda wid: (text, ""))
    real = importlib.util.spec_from_file_location
    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: real(*a, **k))
    # 让 helper 里重新加载出来的模块也用假 fetch_lock
    orig_exec = type(spec.loader).exec_module

    def patched(self, module):
        orig_exec(self, module)
        if getattr(module, "__name__", "") == "vol_gate":
            module.fetch_lock = lambda wid: (text, "")
    monkeypatch.setattr(type(spec.loader), "exec_module", patched)


def _run(monkeypatch, text, **env):
    monkeypatch.setattr("guji_manager._cv.workspace_id", lambda ws: "995ejelvk0")
    _vg(monkeypatch, text)
    for k in ("GUJI_LOCK_ENFORCE", "GUJI_LOCK_SKIP", "GUJI_ACTOR"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    cli_db._write_lock_guard(Path("/tmp/x"), "sync", False)


LOCKED = "状态：锁定\n\n谁：QTW总览\n"


def test_warn_only_by_default(monkeypatch, capsys):
    _run(monkeypatch, LOCKED)
    assert "写库锁" in capsys.readouterr().err


def test_enforce_blocks(monkeypatch):
    with pytest.raises(SystemExit):
        _run(monkeypatch, LOCKED, GUJI_LOCK_ENFORCE="1")


def test_holder_passes(monkeypatch, capsys):
    _run(monkeypatch, LOCKED, GUJI_LOCK_ENFORCE="1", GUJI_ACTOR="QTW")
    assert capsys.readouterr().err == ""


def test_unlocked_silent(monkeypatch, capsys):
    _run(monkeypatch, "状态：已解锁\n", GUJI_LOCK_ENFORCE="1")
    assert capsys.readouterr().err == ""


def test_dry_run_skips(monkeypatch):
    monkeypatch.setenv("GUJI_LOCK_ENFORCE", "1")
    cli_db._write_lock_guard(Path("/tmp/x"), "sync", True)
