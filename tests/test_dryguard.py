"""演练（--dry-run）严格只读：任何外写出口在 GUJI_DRY_RUN=1 下直接报错（GM4 12-02，接 #1621）。"""
import argparse
import os
import subprocess
from pathlib import Path

import pytest

from guji_manager import collect, commands, dryguard
from guji_manager.datastore import d1conn


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv(dryguard.ENV, raising=False)


def test_guard_noop_when_inactive():
    dryguard.guard("什么都能写")           # 没进演练：不报错


def test_guard_raises_when_active(monkeypatch):
    monkeypatch.setenv(dryguard.ENV, "1")
    with pytest.raises(dryguard.DryRunWriteError):
        dryguard.guard("x")


@pytest.mark.parametrize("cmd", [
    ["guji", "db", "sync", "-w", "ws"],
    ["guji", "db", "push", "-w", "ws"],
    ["guji", "pending", "resolve", "01", "1:1:1:1", "--event", "e"],
    ["guji", "pending", "settle", "x"],
    ["guji", "swap", "book-text", "--push"],
    ["guji", "products", "pack", "push", "01"],
])
def test_write_subcommands_refused(monkeypatch, cmd):
    monkeypatch.setenv(dryguard.ENV, "1")
    with pytest.raises(dryguard.DryRunWriteError):
        collect._run(cmd, dict(os.environ))


def test_read_subcommands_allowed(monkeypatch):
    monkeypatch.setenv(dryguard.ENV, "1")
    dryguard.guard_cmd(["guji", "db", "pull", "-w", "ws"])
    dryguard.guard_cmd(["guji", "cellvotes", "draft", "1"])


def test_cursor_not_written_in_dry(monkeypatch, tmp_path):
    monkeypatch.setenv(dryguard.ENV, "1")
    with pytest.raises(dryguard.DryRunWriteError):
        collect.save_cursor(tmp_path, "t", 5, [])
    assert not list(tmp_path.rglob("*.json"))


def test_http_backend_writes_refused(monkeypatch):
    monkeypatch.setenv(dryguard.ENV, "1")
    be = d1conn.HttpBackend.__new__(d1conn.HttpBackend)      # 不连网：闸在发请求之前
    with pytest.raises(dryguard.DryRunWriteError):
        be.batch([("INSERT INTO t VALUES (1)", [])])
    with pytest.raises(dryguard.DryRunWriteError):
        be.put_body("0" * 64, "x")


def test_publish_refused(monkeypatch):
    from guji_manager import swap
    monkeypatch.setenv(dryguard.ENV, "1")
    called = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: called.append(a))
    with pytest.raises(dryguard.DryRunWriteError):
        swap.publish_batch(["01"], "988g3f0wsu")
    assert not called


def test_handoff_push_refused(monkeypatch, tmp_path):
    monkeypatch.setenv(dryguard.ENV, "1")
    with pytest.raises(dryguard.DryRunWriteError):
        collect.push_handoff(tmp_path, [])


def test_pack_and_cos_and_r2_writes_refused(monkeypatch):
    from guji_manager.datastore import packs, cos_tier
    monkeypatch.setenv(dryguard.ENV, "1")
    with pytest.raises(dryguard.DryRunWriteError):
        packs._call(object(), "PUT", "k")
    with pytest.raises(dryguard.DryRunWriteError):
        cos_tier.Cos.__new__(cos_tier.Cos)._req("PUT", "k", data=b"x")


def test_dry_flag_enters_guard(monkeypatch):
    # enter() 直接写 os.environ；先 setenv 让 monkeypatch 记下「原来没有」，收尾才会删掉，
    # 不然下面 delenv 记的是 "1"，收尾又写回 "1"，漏给同一 worker 后面的测试（test_uid 的 push 被演练闸拦）
    monkeypatch.setenv(dryguard.ENV, "0")
    seen = {}
    wrapped = commands._dry_aware(lambda a: seen.setdefault("on", dryguard.active()))
    wrapped(argparse.Namespace(dry_run=True))
    assert seen["on"] is True
    monkeypatch.delenv(dryguard.ENV, raising=False)
    seen.clear()
    wrapped(argparse.Namespace(dry_run=False))
    assert seen["on"] is False


def test_every_registered_command_is_dry_aware():
    for name, (_add, fn) in commands.COMMANDS.items():
        assert hasattr(fn, "__wrapped__"), f"{name} 没套演练闸"


def test_jobs_db_write_refused(monkeypatch):
    from guji_manager.jobs import d1
    monkeypatch.setenv(dryguard.ENV, "1")
    be = d1._HttpBackend.__new__(d1._HttpBackend)
    with pytest.raises(dryguard.DryRunWriteError):
        be.batch([("INSERT INTO t VALUES (1)", [])])


def test_git_push_helpers_refused(monkeypatch, tmp_path):
    from guji_manager.snap import gitio
    monkeypatch.setenv(dryguard.ENV, "1")
    ran = []
    with pytest.raises(dryguard.DryRunWriteError):
        gitio.push_commit(tmp_path, "abc", "b", git=lambda *a, **k: ran.append(a))
    assert not ran
