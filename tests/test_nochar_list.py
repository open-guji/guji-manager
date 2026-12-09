# -*- coding: utf-8 -*-
from types import SimpleNamespace as NS

from guji_manager.feedback.levels import SETTLED_VS
from guji_manager.u_migrate import nochar_cells


def _e(i, key, ts, v, level, **pl):
    return NS(id=i, kind="confirm", target=NS(key=key, unit="cell"), ts=ts, batch="b", seq=i, actor="user",
              payload={"v": v, "level": level, **pl})


def test_sources_marked_and_ai_does_not_override_human():
    evs = [
        _e(1, "1:3:2:1", 1, "nochar_ack", "ai", basis="ai_nochar", by="claude-x"),
        _e(2, "1:3:2:2", 1, "nochar_ack", "human", note="ai_confirm", by="u1"),
        _e(3, "1:3:2:3", 1, "confirm", "human", shape="天"),                         # 人裁给了字
        _e(4, "1:3:2:3", 2, "nochar_ack", "ai", basis="ai_nochar", by="claude-x"),   # 更晚的 AI 判无字：不压人裁
        _e(5, "1:3:2:4", 1, "nochar_ack", "human"), _e(6, "1:3:2:4", 2, "confirm", "human", shape="地"),  # 后来人给了字
    ]
    rows, skipped = nochar_cells(evs, set(SETTLED_VS))
    assert {r["cell"]: r["source"] for r in rows} == {"1:3:2:1": "ai_nochar", "1:3:2:2": "human_ack"}
    assert skipped == 1


def test_non_pin_ignored():
    e = _e(1, "1:3:2:1", 1, "nochar_ack", "machine")
    assert nochar_cells([e], set(SETTLED_VS)) == ([], 0)


def test_latest_human_ai_nochar_does_not_override_human(monkeypatch):
    """level=ai 的 nochar_ack（basis=ai_nochar）晚到也不压已有人裁（GM3 12-06）。"""
    from guji_manager.feedback import web_votes as WV
    import guji_manager.u_stamp as US
    monkeypatch.setattr(US, "current_cell", lambda d: d["cell"])
    h = _e(1, "1:3:2:3", 1, "confirm", "human", shape="天")
    a = _e(2, "1:3:2:3", 5, "nochar_ack", "ai", basis="ai_nochar")
    for ev in (h, a):
        ev.target.anchor = None
    got = WV.latest_human([h, a])
    assert got["1:3:2:3"].id == 1
    # 反过来：AI 先判、人后给字 → 人裁；人点确认无字（level=human）照常覆盖
    h2 = _e(3, "1:3:2:4", 9, "nochar_ack", "human")
    h2.target.anchor = None
    h1 = _e(4, "1:3:2:4", 1, "confirm", "human", shape="地")
    h1.target.anchor = None
    assert WV.latest_human([h1, h2])["1:3:2:4"].id == 3
