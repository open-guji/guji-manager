"""`guji pending add` 只按本格查身份账盖 u（GM2 12-04）：别页缺格（UidMissing）不拖住这一格；账里没有的格照开不盖 u。"""
from __future__ import annotations

import argparse
import json

from guji_manager import cli_pending, u_stamp
from guji_manager.review import pending_items as P
from guji_manager.uid.ledger import UidMissing

B = "38"


import pytest


@pytest.fixture(autouse=True)
def _no_human_lookup(monkeypatch):
    """重开复审卡会查现行人裁字（GM2 12-25）；这里不连库。"""
    monkeypatch.setattr(cli_pending, "_human_for_reopen", lambda *a, **k: {})
    monkeypatch.setattr(cli_pending, "_prior_answers", lambda *a, **k: {})   # 新闸（GM4 12-27）也查中心库，单测不连库；别的测试漏出 ws 环境变量时它会真去查


def _args(tmp_path, *refs):
    sub = argparse.ArgumentParser().add_subparsers()
    cli_pending.add_parser(sub)
    ns = sub.choices["pending"].parse_args(["add", B, *refs, "--data", str(tmp_path), "--text-id", "tbk0000000",
                                            "--chapter", "038", "--by", "t", "--recheck", "--recheck-intent", "ask_again", "--reason", "ref_gap"])
    return ns


def _ledger(monkeypatch, m):
    seen = []

    def ref(cid):
        seen.append(cid)
        if cid not in m:
            raise UidMissing(cid)
        return m[cid]
    monkeypatch.setattr(u_stamp, "_cell_ref", lambda: ref)
    return seen


def _rows(tmp_path):
    f = P.items_path(tmp_path, "tbk0000000", "038")
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_add_stamps_only_named_cell(tmp_path, monkeypatch):
    seen = _ledger(monkeypatch, {f"{B}:126:1:10a": 18975})      # 66:5:-1 不在账里，与本格无关
    assert cli_pending.cmd_pending(_args(tmp_path, "126:1:10a")) == 0
    rows = _rows(tmp_path)
    assert [(r["cell"], r.get("u"), r["state"]) for r in rows] == [("126:1:10a", 18975, "open")]
    assert seen == [f"{B}:126:1:10a"]                           # 只查了这一格


def test_add_missing_cell_opens_without_u(tmp_path, monkeypatch, capsys):
    _ledger(monkeypatch, {f"{B}:126:1:10a": 18975})
    a = _args(tmp_path, "66:5:-1", f"{B}:126:1:10a")
    a.allow_no_u = True                                         # 缺省拒绝，确实没账的才放行
    assert cli_pending.cmd_pending(a) == 0
    got = {r["cell"]: r.get("u") for r in _rows(tmp_path)}
    assert got == {"66:5:-1": None, "126:1:10a": 18975}
    assert "66:5:-1" in capsys.readouterr().err


def test_add_book_without_ledger_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(u_stamp, "_cell_ref", lambda: (lambda cid: cid))   # 册没账：cell_ref 恒等
    assert cli_pending.cmd_pending(_args(tmp_path, "126:1:10a")) == 0
    assert "u" not in _rows(tmp_path)[0]


def test_add_missing_cell_refused_by_default(tmp_path, monkeypatch):
    """账里查不到的格缺省不开卡（12-25：没 u 的卡对账与落票都配不上）。"""
    _ledger(monkeypatch, {f"{B}:126:1:10a": 18975})
    with pytest.raises(SystemExit, match="allow-no-u"):
        cli_pending.cmd_pending(_args(tmp_path, "66:5:-1"))
    assert not P.items_path(tmp_path, "tbk0000000", "038").exists()


def test_recheck_without_reason_refused(tmp_path, monkeypatch):
    _ledger(monkeypatch, {f"{B}:126:1:10a": 18975})
    a = _args(tmp_path, "126:1:10a")
    a.reason = None
    with pytest.raises(SystemExit) as e:
        cli_pending.cmd_pending(a)
    assert "没有原因可沿用" in str(e.value)
    assert not P.items_path(tmp_path, "tbk0000000", "038").exists()


def test_recheck_unknown_needs_why_and_is_recorded(tmp_path, monkeypatch):
    _ledger(monkeypatch, {f"{B}:126:1:10a": 18975})
    a = _args(tmp_path, "126:1:10a")
    a.reason, a.allow_unknown = None, True
    with pytest.raises(SystemExit):
        cli_pending.cmd_pending(a)
    a.unknown_why = "说不清"
    assert cli_pending.cmd_pending(a) == 0
    doc = _rows(tmp_path)[0]["doc"]
    assert doc["pending_reason"] == "unknown" and "说不清" in doc["pending_reason_detail"]
