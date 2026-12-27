# -*- coding: utf-8 -*-
"""db push/sync 写前读写库锁（GM4 12-06；判锁在包内 write_lock.py）：缺省只提醒、ENFORCE 硬拦、持锁人放行、读不到锁不拦。"""
from pathlib import Path

import pytest
from guji_manager import waive as _waive

from guji_manager import cli_db, write_lock as WL


def _run(monkeypatch, text, commit_time=None, **env):
    monkeypatch.setattr("guji_manager._cv.workspace_id", lambda ws: "995ejelvk0")
    monkeypatch.setattr(WL, "fetch_lock", lambda wid: (text, ""))
    monkeypatch.setattr(WL, "fetch_commit_time", lambda wid: commit_time)
    for k in ("GUJI_ACTOR",):
        monkeypatch.delenv(k, raising=False)
    _waive.revoke(monkeypatch, "lock_waive"); _waive.revoke(monkeypatch, "lock_skip")
    for k, v in env.items():
        if k == "GUJI_LOCK_WAIVE":
            _waive.grant(monkeypatch, "lock_waive", v)
        else:
            monkeypatch.setenv(k, v)
    cli_db._write_lock_guard(Path("/tmp/x"), "sync", False)


LOCKED = "状态：锁定\n\n谁：QTW总览\n"
LOCKED_GM4 = "状态：锁定\n\n谁：GM4\n"   # 不写「至 HH:MM」＝一直有效；写 23:59 会随当前时刻（UTC 08–12 点）变成已过期而测试变红（12-07）


def test_blocks_by_default_exit_75(monkeypatch, capsys):
    """12-23 起缺省硬拦：别人持锁且没过期＝退出码 75（临时失败），报错写谁锁的。"""
    with pytest.raises(SystemExit) as e:
        _run(monkeypatch, LOCKED)
    assert e.value.code == 75
    err = capsys.readouterr().err
    assert "QTW总览" in err and "75" in err


def test_unknown_wording_blocks_and_reports_text(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        _run(monkeypatch, "状态：占着呢\n谁：QTW总览\n")
    assert "占着呢" in capsys.readouterr().err


def test_waive_needs_reason_and_logs(monkeypatch, tmp_path, capsys):
    log = tmp_path / "w.log"
    _run(monkeypatch, LOCKED, GUJI_LOCK_WAIVE="紧急重推丢的票", GUJI_LOCK_WAIVE_LOG=str(log), GUJI_ACTOR="GM2")
    assert "紧急重推丢的票" in log.read_text(encoding="utf-8")
    assert "已放行" in capsys.readouterr().err


def test_no_expiry_lock_expires_after_two_hours(monkeypatch, capsys):
    import datetime as dt
    _run(monkeypatch, LOCKED, commit_time=dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3))        # 没写至何时、锁文件 3 小时前提交的：过期，不拦


def test_holder_exact_passes(monkeypatch, capsys):
    _run(monkeypatch, LOCKED_GM4, GUJI_ACTOR="GM4")
    assert capsys.readouterr().err == ""


def test_prefix_actor_does_not_pass(monkeypatch):
    with pytest.raises(SystemExit):        # GUJI_ACTOR=GM 不能放行 GM4 的锁（GM2 审）
        _run(monkeypatch, LOCKED_GM4, GUJI_ACTOR="GM")


def test_is_holder():
    assert WL.is_holder("QTW-总览", "QTW") and WL.is_holder("gm4", "GM4")
    assert not WL.is_holder("GM4", "GM") and not WL.is_holder("", "GM4") and not WL.is_holder("GM4", "")


def test_unlocked_silent(monkeypatch, capsys):
    _run(monkeypatch, "状态：已解锁\n", )
    assert capsys.readouterr().err == ""


def test_dry_run_skips(monkeypatch):
    cli_db._write_lock_guard(Path("/tmp/x"), "sync", True)


def test_same_judgement_as_vol_gate():
    import importlib.util
    spec = importlib.util.spec_from_file_location("vol_gate", Path(WL.__file__).resolve().parents[1] / "scripts" / "vol_gate.py")
    vg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vg)
    for t in ("状态：已解锁", "状态：锁定", "状态：锁定，至 00:01", "状态：锁定，至 23:59"):
        assert bool(WL.locked(t)) == bool(vg.locked(t)), t


def test_locked_recognizes_yi_suoding_wording():
    """12-23：殿本写库锁文件写「状态：已锁定」，旧正则只认「锁定」，锁形同虚设（GM4 的 land-web 推库 5 次撞 ZM 持锁期）。"""
    from guji_manager import write_lock as W
    assert W.locked("状态：已锁定\n\n谁：ZM-收尾") == "锁定（未写至何时）"
    import datetime as dt
    now = dt.datetime(2026, 12, 23, 10, 0, tzinfo=dt.timezone.utc)      # 固定时刻：UTC 10:00、洛杉矶 02:00，「至 11:00」两种读法都还没到
    assert "锁定至 11:00" in W.locked("状态：已锁定，至 11:00\n谁：ZM", now)
    assert W.locked("状态：已解锁") == ""
