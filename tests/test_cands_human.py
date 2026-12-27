"""重开复审卡并入现行人裁字（GM2 12-25，SJ：史記 03 114:2:20 u26306 人裁「𬺢」）。"""
from types import SimpleNamespace

import pytest

from guji_manager import cli_pending
from guji_manager.review.cands_human import human_chars_by_u, inject_human


def test_latest_human_per_u():
    rows = [[26306, "𬺢", "2026-12-24T01:00:00Z"], [26306, "X", "2026-12-23T01:00:00Z"], [5, "字", "t"]]
    assert human_chars_by_u("ws", [26306, 5, 26306], "03", query=lambda sql, p: rows) == {26306: "𬺢", 5: "字"}


def test_inject_puts_human_first_and_clears_why():
    cards = [{"id": "b:1:1:1", "u": 1, "cands": {"v": "cands/1", "by": "x", "top": 2, "list": [{"c": "甲"}, {"c": "乙"}]}},
             {"id": "b:1:1:2", "u": 2, "cands": {"v": "cands/1", "by": "", "top": 0, "list": [], "why": "none"}},
             {"id": "b:1:1:3", "u": 3, "cands": {"list": [{"c": "丙"}]}}]
    assert inject_human(cards, {1: "𬺢", 2: "丁", 3: "丙"}) == 2
    assert [x["c"] for x in cards[0]["cands"]["list"]] == ["𬺢", "甲", "乙"]
    assert cards[1]["cands"]["list"][0]["c"] == "丁" and "why" not in cards[1]["cands"]
    assert [x["c"] for x in cards[2]["cands"]["list"]] == ["丙"]       # 已有的不重复
    assert inject_human(cards, {1: "𬺢"}) == 0                          # 幂等


def _a(**k):
    return SimpleNamespace(refs=["114:2:20"], recheck=True, dry_run=False, **k)


def test_reopen_refused_when_human_unreadable(monkeypatch):
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "central_marker", lambda ws: {"ws": "w"}, raising=False)
    import guji_manager.review.cands_human as H
    monkeypatch.setattr(H, "human_chars_by_u", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    store = SimpleNamespace(items={})
    with pytest.raises(SystemExit):
        cli_pending._human_for_reopen(_a(), "/tmp/ws", store, {"114:2:20": 26306})


def test_plain_new_card_not_queried():
    a = SimpleNamespace(refs=["1:1:1"], recheck=False, dry_run=False)
    assert cli_pending._human_for_reopen(a, "/tmp/ws", SimpleNamespace(items={}), {"1:1:1": 1}) == {}


def test_manual_cands():
    a = SimpleNamespace(cand=["装", "裝", "装"], cand_by="SJ 书线看图")
    m = cli_pending._manual_cands(a)
    assert [x["c"] for x in m["list"]] == ["装", "裝"] and m["by"] == "manual@SJ 书线看图" and m["list"][0]["src"]["manual"] == 1
    assert cli_pending._manual_cands(SimpleNamespace(cand=[], cand_by=None)) is None
    with pytest.raises(SystemExit):
        cli_pending._manual_cands(SimpleNamespace(cand=["装"], cand_by=None))
    with pytest.raises(SystemExit):
        cli_pending._manual_cands(SimpleNamespace(cand=["装饰"], cand_by="x"))


def test_same_u_other_book_not_mixed():
    """同 u 不同册：SQL 必须带 book 条件和册号各写法；不带册号直接拒。"""
    seen = {}

    def q(sql, p):
        seen["sql"], seen["p"] = sql, p
        return []
    human_chars_by_u("ws", [7], "3", query=q)
    assert "book IN" in seen["sql"] and seen["p"][0] == "ws" and set(seen["p"][1:-1]) == {"3", "03", "003"} and seen["p"][-1] == 7
    with pytest.raises(ValueError):
        human_chars_by_u("ws", [7], "", query=q)
    # 两本书模拟：库里 04 册的 u=7 人裁「乙」、03 册的 u=7 人裁「甲」，按册各取各的
    db = {"03": [[7, "甲", "t"]], "04": [[7, "乙", "t"]]}

    def q2(sql, p):
        return [r for b in p[1:-1] if b in db for r in db[b]]
    assert human_chars_by_u("ws", [7], "03", query=q2) == {7: "甲"}
    assert human_chars_by_u("ws", [7], "4", query=q2) == {7: "乙"}


def test_reopen_guard_blocks_any_answer_without_reason():
    """GM4 12-27：已有人答过（含认不出／坏字等）的格重开 ask_again 复审卡，没写理由就拦；写了放行；verify_landed 不拦。"""
    us = {"1:1:1": 7, "1:1:2": 8, "1:1:3": 9}
    prior = {7: {"kind": "confirm", "value": "甲"}, 9: {"kind": "unrec", "value": ""}}
    a = SimpleNamespace(refs=["1:1:1", "1:1:2", "1:1:3"], recheck_intent="ask_again", reopen_reason=None)
    msg = cli_pending._reopen_blocked(a, us, prior)
    assert msg.startswith("✗") and "甲" in msg and "认不出" in msg and "1:1:2" not in msg
    assert cli_pending._reopen_blocked(SimpleNamespace(refs=a.refs, recheck_intent="ask_again", reopen_reason="新依据"), us, prior) == ""
    assert cli_pending._reopen_blocked(SimpleNamespace(refs=a.refs, recheck_intent="verify_landed", reopen_reason=None), us, prior) == ""
    assert cli_pending._reopen_blocked(a, us, {}) == ""
