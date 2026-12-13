# -*- coding: utf-8 -*-
"""publish-batch 节流与册号文件（GM4 12-06）。"""
import time
from types import SimpleNamespace

from guji_manager import cli_publish as CP


def _iso(h_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - h_ago * 3600))


def test_age():
    assert CP.last_run_age_hours([]) is None
    age = CP.last_run_age_hours([{"createdAt": _iso(5)}, {"createdAt": _iso(1)}])
    assert 0.9 < age < 1.1


def test_throttled(monkeypatch, tmp_path):
    monkeypatch.setattr("guji_manager.swap._proofing_runs", lambda *a, **k: [{"createdAt": _iso(1)}])
    called = []
    monkeypatch.setattr("guji_manager.swap.publish_batch", lambda *a, **k: called.append(a) or "success")
    a = SimpleNamespace(text_id="tbk0000000", books=["054"], from_file=None, min_gap_hours=3, dry_run=False)
    assert CP.cmd_publish_batch(a) == 3 and not called


def test_publish_and_clear(monkeypatch, tmp_path):
    monkeypatch.setattr("guji_manager.swap._proofing_runs", lambda *a, **k: [{"createdAt": _iso(5)}])
    got = []
    monkeypatch.setattr("guji_manager.swap.publish_batch", lambda books, tid: got.append((books, tid)) or "success")
    f = tmp_path / "q.txt"
    f.write_text("# 说明：不是册号 054\n054,055\n058\n", encoding="utf-8")
    a = SimpleNamespace(text_id="tbk0000000", books=["047"], from_file=str(f), min_gap_hours=3, dry_run=False)
    assert CP.cmd_publish_batch(a) == 0
    assert got == [(["047", "054", "055", "058"], "tbk0000000")] and f.read_text() == "# 说明：不是册号 054\n"


def test_failure_keeps_file(monkeypatch, tmp_path):
    monkeypatch.setattr("guji_manager.swap._proofing_runs", lambda *a, **k: [])
    monkeypatch.setattr("guji_manager.swap.publish_batch", lambda *a, **k: "failure")
    f = tmp_path / "q.txt"
    f.write_text("054\n", encoding="utf-8")
    a = SimpleNamespace(text_id="tbk0000000", books=[], from_file=str(f), min_gap_hours=3, dry_run=False)
    assert CP.cmd_publish_batch(a) == 1 and f.read_text() == "054\n"
