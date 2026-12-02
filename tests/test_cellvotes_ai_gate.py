"""cellvotes write 写票硬闸（2026-12-02，CV0／协调者定）：AI 会话从离线票文件写票，投票人名不带 -AI 的拒写。"""
from __future__ import annotations

import pytest

from guji_manager.cli_cellvotes import ai_voter_gate

FILE = {"votes_from": "文件 /tmp/x.jsonl"}
INBOX = {"votes_from": "中心库网站收件箱 web_inbox（按条目，seq≤12）"}


def _row(key, by, level):
    return {"id": key, "v": "confirm", "shape": "部", "by": by, "level": level, "channel": "web_vote"}


@pytest.fixture
def ai_env(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")


@pytest.fixture
def no_ai_env(monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)


def test_ai_session_file_votes_without_ai_name_refused(ai_env):
    rows = [_row("01:70:6:3", "anon:SJ-cmp-1201", "human"), _row("01:1:1:1", "anon:SJ-lac-1129-AI", "ai"),
            _row("01:1:1:2", "anon:SJ-x-AI、anon:sheldon", "human")]
    assert ai_voter_gate(FILE, rows) == ["01:70:6:3", "01:1:1:2"]


def test_ai_session_inbox_votes_pass(ai_env):
    assert ai_voter_gate(INBOX, [_row("01:70:6:3", "member:KPMPK8HK", "human")]) == []


def test_non_ai_session_not_checked(no_ai_env):
    assert ai_voter_gate(FILE, [_row("01:70:6:3", "anon:SJ-cmp-1201", "human")]) == []
