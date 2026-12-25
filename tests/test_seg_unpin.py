"""guji seg unpin：停用整列钉（status=retired），cv 只采信 active。"""
import json
from types import SimpleNamespace as NS

import pytest

from guji_manager import cli_seg
from guji_manager import seg_pin as sp


def _setup(tmp_path, monkeypatch):
    path = tmp_path / "items.jsonl"
    rows = [{"id": "003:52:4", "status": "active", "history": []},
            {"id": "003:52:12", "status": "active"},
            {"id": "004:28:3", "status": "stale"}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setattr(sp, "items_path", lambda: path)
    return path


def _args(**kw):
    return NS(**{"workspace": None, "why": "", "write": False, **kw})


def test_unpin_dry_run_does_not_write(tmp_path, monkeypatch):
    path = _setup(tmp_path, monkeypatch)
    before = path.read_text(encoding="utf-8")
    cli_seg._cmd_unpin(_args(targets=["003:52:4"]))
    assert path.read_text(encoding="utf-8") == before


def test_unpin_write_retires_only_active(tmp_path, monkeypatch):
    path = _setup(tmp_path, monkeypatch)
    cli_seg._cmd_unpin(_args(targets=["003:52:4", "004:28:3", "009:1:1"], write=True, why="列窗纠偏"))
    rows = {r["id"]: r for r in sp.read_items(path)}
    assert rows["003:52:4"]["status"] == "retired"
    assert rows["003:52:4"]["history"][-1]["change"] == "retired"
    assert rows["003:52:12"]["status"] == "active"
    assert rows["004:28:3"]["status"] == "stale"


def test_unpin_write_needs_why(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    with pytest.raises(SystemExit):
        cli_seg._cmd_unpin(_args(targets=["003:52:4"], write=True))
