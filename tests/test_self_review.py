"""书线本书自审（ai_hold.self_reviewed）：默认关；只放清单里逐格登记的字，反例都拒。"""
from pathlib import Path

from guji_manager import ai_hold as H

ROW = "ws1\t004\t123\t甲\t乙\t看清\tMJ会话\tcmsg_x 01:05 PST\t2026-12-24"


import pytest

_REAL_PAIR = H.pair_blocked


@pytest.fixture(autouse=True)
def _no_pair(monkeypatch):
    monkeypatch.setattr(H, "pair_blocked", lambda a, b: None)       # 默认不拦；专门的用例单测 pair_blocked


def _setup(tmp_path, monkeypatch, rows, enabled=True):
    f = Path(tmp_path) / "书线看图放行格.tsv"
    f.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(H, "_SELF", f)
    if enabled:
        monkeypatch.setenv(H.SELF_REVIEW_ENV, "ws1")
    else:
        monkeypatch.delenv(H.SELF_REVIEW_ENV, raising=False)


def test_default_off(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW], enabled=False)
    assert H.self_reviewed("ws1", "4", 123, "甲")[0] is False


def test_pass_and_exact_only(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW])
    assert H.self_reviewed("ws1", "04", 123, "甲", key="9:1:1", cur="乙") == (True, "")
    assert not H.self_reviewed("ws1", "4", 124, "甲")[0]          # 别的 u
    assert not H.self_reviewed("ws1", "4", 123, "丙")[0]          # 字对不上
    assert not H.self_reviewed("ws2", "4", 123, "甲")[0]          # 别的书
    assert not H.self_reviewed("ws1", "4", 123, "甲", cur="丁")[0]   # 现字变了＝登记过期
    assert not H.self_reviewed("ws1", "4", 123, "甲", key="9:1:1a")[0]   # 夹注半格不放


def test_bad_rows_ignored(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["ws1\t004\t*\t甲\t乙\t看清\tMJ\tsrc\td",           # 通配
                                   "ws1\t004\t5\t甲\t乙\t看不清\tMJ\tsrc\td",         # 结论不是看清
                                   "ws1\t004\t6\t甲\t乙\t看清\t\tsrc\td",             # 缺复核会话
                                   "ws1\t004\t7\t甲\t乙\t看清\tMJ\t\td"])             # 缺出处
    for u in (5, 6, 7):
        assert not H.self_reviewed("ws1", "4", u, "甲")[0]


def test_per_book_switch(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ROW, ROW.replace("ws1", "ws2")])
    assert H.self_reviewed("ws1", "4", 123, "甲")[0]
    assert not H.self_reviewed("ws2", "4", 123, "甲")[0]          # 开关只开了 ws1
    monkeypatch.setenv(H.SELF_REVIEW_ENV, "1")
    assert not H.self_reviewed("ws1", "4", 123, "甲")[0]          # 「1」不是全开


def test_pair_blocked_easy_confused():
    assert "易混" in (_REAL_PAIR("干", "千") or "")
    assert _REAL_PAIR("甲", "甲") is None


def test_source_needs_path_or_msg_id(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["ws1\t004\t9\t甲\t乙\t看清\tMJ\t口头说看过\td", "ws1\t004\t10\t甲\t乙\t看清\tMJ\tmj-inbox/x/批1-看图依据.tsv\td\t抽查人B"])
    assert not H.self_reviewed("ws1", "4", 9, "甲")[0]
    assert H.self_reviewed("ws1", "4", 10, "甲")[0]
    assert H.self_review_rows("ws1")[("4", 10)]["checker"] == "抽查人B"
