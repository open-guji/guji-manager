"""12-22：#30283、#30381 在跑时被「vm」取消查不出是谁：取消必须有明确名字，撤在跑的单还要理由。"""
import socket

import pytest

from guji_manager.jobs import cli


def test_cancel_refuses_without_explicit_name(monkeypatch):
    monkeypatch.delenv("GUJI_JOBS_WHO", raising=False)
    with pytest.raises(SystemExit) as ei:
        cli._cancel_actor("", running=False)
    assert "GUJI_JOBS_WHO" in str(ei.value)
    for w in ("vm", "VM", "localhost", socket.gethostname()):
        monkeypatch.setenv("GUJI_JOBS_WHO", w)
        with pytest.raises(SystemExit):
            cli._cancel_actor("", running=False)


def test_cancel_running_needs_why_and_records_both(monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_WHO", "GM2")
    with pytest.raises(SystemExit) as ei:
        cli._cancel_actor("", running=True)
    assert "--why" in str(ei.value)
    assert cli._cancel_actor("钉错 cv", running=True) == "GM2（理由：钉错 cv）"
    assert cli._cancel_actor("", running=False) == "GM2"           # 撤排队中的单：要名字，理由可选


def test_cancel_cli_wires_actor(monkeypatch):
    p = cli.argparse.ArgumentParser()
    sub = p.add_subparsers()
    cli.add_parser(sub)
    a = p.parse_args(["job", "cancel", "5", "--why", "x"])
    assert a.id == 5 and a.why == "x"
