"""AI 放行闸绕过补洞（GM2 12-03，CV0／GM3 定）：网站 AI 账号票挂起、keep_human 拒 AI 名、放行格回库只收机器通道。"""
from __future__ import annotations

import pytest

from guji_manager.feedback.web_votes import triage


def _v(a, ch, voter):
    return {"a": a, "choice": "char", "char": ch, "voter": voter, "ts": 1}


def test_all_ai_voters_held():
    t = triage([_v("1:1:1", "部", "SJ-lac-1129-AI")], "vol01", {})
    assert not t.ready and [d.kind for d in t.held] == ["ai"]


def test_mixed_human_and_ai_voters_written():
    t = triage([_v("1:1:1", "部", "SJ-lac-1129-AI"), _v("1:1:1", "部", "0123456789abcdef")], "vol01", {})
    assert len(t.ready) == 1 and t.ready[0].row("x")["level"] == "human"


def test_ai_exempt_writes_with_basis():
    t = triage([_v("1:1:1", "部", "pua-1129-AI")], "vol01", {}, ai_exempt=("码位归一", "PUA 换标准码位"))
    (d,) = t.ready
    assert d.payload["exempt"] == "码位归一" and d.payload["exempt_basis"] == "PUA 换标准码位"
    assert d.row("x")["level"] == "ai"


@pytest.mark.parametrize("ex", [("改字", "x"), ("码位归一", " ")])
def test_ai_exempt_rejects_other_kinds_or_empty_basis(ex):
    with pytest.raises(ValueError):
        triage([_v("1:1:1", "部", "pua-1129-AI")], "vol01", {}, ai_exempt=ex)


def test_keep_human_refuses_ai_decider(tmp_path):
    from guji_manager.ops import keep_human
    f = tmp_path / "s.jsonl"
    f.write_text('{"v": "relabel", "instance_id": "v2:01:1:1:1", "char": "別"}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="AI 名"):
        keep_human.run(f, decided_by="claude-gm2", basis="x")


def test_lib_backfill_refuses_context_channels():
    from guji_manager.ops import lib_backfill
    lib_backfill.check_channels(lib_backfill.CHANNELS)
    with pytest.raises(SystemExit, match="context"):
        lib_backfill.select({}, {"counts": {}, "in_lib": set(), "evicted": set()}, set(),
                            channels=("match_ref", "context"))
