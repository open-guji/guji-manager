"""演练闸用完要还原：同一进程先演练后真写不能被闸误拦（GM4 12-02，#1622 漏给后续测试）。"""
import argparse
import os

from guji_manager import commands, dryguard


def test_scope_restores_unset(monkeypatch):
    monkeypatch.delenv(dryguard.ENV, raising=False)
    with dryguard.scope(True):
        assert dryguard.active()
    assert not dryguard.active() and dryguard.ENV not in os.environ


def test_scope_restores_previous_value(monkeypatch):
    monkeypatch.setenv(dryguard.ENV, "0")
    with dryguard.scope(True):
        assert dryguard.active()
    assert os.environ[dryguard.ENV] == "0"


def test_scope_restores_on_error(monkeypatch):
    monkeypatch.delenv(dryguard.ENV, raising=False)
    try:
        with dryguard.scope(True):
            raise RuntimeError("x")
    except RuntimeError:
        pass
    assert not dryguard.active()


def test_dry_then_real_in_one_process(monkeypatch):
    monkeypatch.delenv(dryguard.ENV, raising=False)
    seen = []
    fn = commands._dry_aware(lambda a: seen.append(dryguard.active()))
    fn(argparse.Namespace(dry_run=True))
    fn(argparse.Namespace(dry_run=False))
    assert seen == [True, False] and not dryguard.active()
