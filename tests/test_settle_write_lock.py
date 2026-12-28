"""pending-settle --apply 直连库写，过写库锁（和 db push/sync、收单、land-web 同一套 cli_db._write_lock_guard；GM3 12-28）。"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from guji_manager import cli_settle as CS


def _args(apply=True):
    return SimpleNamespace(pull=False, apply=apply, force_window=False, by=None, cells=None, vol=None, batch=None, sync=False, json=False, rows=None)


@pytest.fixture
def env(monkeypatch):
    from guji_manager import _cv, write_lock as WL
    from guji_manager.review import settle_sync as S
    monkeypatch.setattr(_cv, "central_marker", lambda d: {"ws": "96mid1ogzk"})
    monkeypatch.setattr(_cv, "workspace_id", lambda d: "96mid1ogzk")
    monkeypatch.setattr(WL, "fetch_commit_time", lambda b: None)
    monkeypatch.setenv("GUJI_ACTOR", "GM4")
    reached = []

    def boom(*a, **k):
        reached.append(1)
        raise RuntimeError("reached")
    monkeypatch.setattr(S, "sync_workspace", boom)
    from guji_manager.datastore import workcopy
    monkeypatch.setattr(workcopy, "data_dir", lambda ws_dir: Path("/x"))
    return SimpleNamespace(WL=WL, reached=reached, mp=monkeypatch)


def test_apply_blocked_when_locked_by_other(env, capsys):
    env.mp.setattr(env.WL, "fetch_lock", lambda b: ("状态：锁定\n谁：ZM\n", ""))
    with pytest.raises(SystemExit) as e:
        CS._one(Path("/ws"), _args(), None)
    assert e.value.code == 75 and not env.reached
    err = capsys.readouterr().err
    assert "ZM" in err and "96mid1ogzk" in err and "pending-settle --apply" in err


def test_apply_passes_for_holder_and_when_unlocked(env):
    env.mp.setattr(env.WL, "fetch_lock", lambda b: ("状态：锁定\n谁：ZM-page\n", ""))
    env.mp.setenv("GUJI_ACTOR", "ZM")
    with pytest.raises(RuntimeError):            # 过了锁，走到 sync_workspace
        CS._one(Path("/ws"), _args(), None)
    env.mp.setenv("GUJI_ACTOR", "GM4")
    env.mp.setattr(env.WL, "fetch_lock", lambda b: ("状态：已解锁", ""))
    with pytest.raises(RuntimeError):
        CS._one(Path("/ws"), _args(), None)
    assert len(env.reached) == 2


def test_dry_run_does_not_check_lock(env):
    env.mp.setattr(env.WL, "fetch_lock", lambda b: (_ for _ in ()).throw(AssertionError("干跑不该查锁")))
    with pytest.raises(RuntimeError):
        CS._one(Path("/ws"), _args(apply=False), None)
