"""pending-settle --apply 直连库写，过写库锁（和 db push/sync、收单、land-web 同一套 cli_db._write_lock_guard；GM3 12-28）。"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from guji_manager import cli_settle as CS

import pytest as _pytest_gate


@_pytest_gate.fixture(autouse=True)
def _close_rule_live(monkeypatch):
    """硬闸（CLOSE_RULE_LIVE）本身另有测试；这个文件测的是真关逻辑，先放开。"""
    from guji_manager.review import settle_sync as _S
    monkeypatch.setattr(_S, "CLOSE_RULE_LIVE", True)




@pytest.fixture(autouse=True)
def _pack_gate_open(monkeypatch, tmp_path):
    """对账现在要先核书文跟没跟上 main 包（text_pack_gate）：这些测试关心别的，默认放行；专测它的用例自己改回。"""
    from guji_manager.review import settle_sync as _S
    monkeypatch.setattr(_S, "_pack_gate_why", lambda *a, **k: None)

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


def test_multi_workspace_locked_book_only_skipped(monkeypatch, capsys):
    """多本一起跑：一本被锁只跳那本，其余照跑；全被锁才返回 75。"""
    from guji_manager import cli_settle as CS2
    from guji_manager.uid import checku_report
    from guji_manager import dbconfig
    from guji_manager.datastore import connect as dc
    calls = []

    def one(d, a, conn):
        calls.append(d.name)
        if d.name == "locked":
            raise SystemExit(75)
        return {"ws": d.name, "rows": [], "files": 0, "open": 0, "resolved": 0, "recheck_resolved": 0, "recheck_kept": 0}
    monkeypatch.setattr(CS2, "_one", one)
    monkeypatch.setattr(dbconfig, "apply_env", lambda: None)
    monkeypatch.setattr(dc, "connect", lambda: None)
    roots = {"a": Path("/a"), "locked": Path("/locked"), "c": Path("/c")}
    monkeypatch.setattr(checku_report, "find_workspaces", lambda r: roots)
    a = SimpleNamespace(sync=False, apply=True, roots="/r", workspace=None, json=False, rows=None)
    assert CS2.cmd_pending_settle(a) == 0 and sorted(calls) == ["a", "c", "locked"]
    roots.pop("a"); roots.pop("c"); calls.clear()
    assert CS2.cmd_pending_settle(a) == 75


def test_renumber_progress_apply_checks_lock(env, tmp_path, capsys):
    """renumber --progress --apply 直连库删改进度行，也过写库锁；干跑不查。"""
    from guji_manager.ops import renumber as R
    env.mp.setattr(env.WL, "fetch_lock", lambda b: ("状态：锁定\n谁：ZM\n", ""))
    with pytest.raises(SystemExit) as e:
        R.main(["--text", "96mid1ogzk", "--to-width", "2", "--progress", "--apply"])
    assert e.value.code == 75


def test_web_backfill_write_checks_lock_dry_run_does_not(monkeypatch):
    """uid web-backfill：--write 过写库锁（别人持锁退出码 75，不连库）；不带 --write 不查锁。"""
    import argparse
    import pytest
    from guji_manager import cli_db, write_lock as W
    from guji_manager.uid import cli as U
    calls = []
    monkeypatch.setattr(cli_db, "_write_lock_guard", lambda ws, act, dry: (calls.append((ws, act, dry)), (_ for _ in ()).throw(SystemExit(75)))[1])
    import guji_manager.datastore.connect as C
    monkeypatch.setattr(C, "connect", lambda **k: (_ for _ in ()).throw(AssertionError("被锁时不该连库")))
    a = argparse.Namespace(write=True, ws="988g3f0wsu", book="x", branch=None, site_book="s", site_vol="v", out="/tmp/x")
    with pytest.raises(SystemExit) as e:
        U.cmd_web_backfill(a)
    assert e.value.code == 75 and calls == [("988g3f0wsu", "ops", False)]
    a.write = False
    monkeypatch.setattr(C, "connect", lambda **k: (_ for _ in ()).throw(RuntimeError("到连库了")))
    with pytest.raises(RuntimeError):
        U.cmd_web_backfill(a)
    assert len(calls) == 1
