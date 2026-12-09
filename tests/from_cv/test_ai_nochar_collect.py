# -*- coding: utf-8 -*-
"""AI 判无字（confirm v=nochar_ack、level=ai、basis=ai_nochar；manager doc AI放行规则「AI 判无字」，#1959）落地口径：
只结案——collect 不写 □（human_chars 不给字、nochar 不记它，figure_want 不落）、不进排除名单（crop_exclude 不加）、
同格原有的字照旧。人点的 nochar_ack（level=human）同此。"""
from __future__ import annotations

import pytest
from open_guji_cv.feedback.events import EventLog, EventTarget, make_event
from open_guji_cv.feedback.lookup import human_chars

from guji_manager import collect as C
from guji_manager.feedback.consumers import crop_exclude

AI_NOCHAR = {"v": "nochar_ack", "level": "ai", "channel": "llm", "by": "GM3", "basis": "ai_nochar"}


def _confirm(key, payload, seq=1, ts="2026-12-06T00:00:00Z", actor="user"):
    pg, col, slot = (int(x) for x in key.split(":")[1:])
    return make_event("b-nochar", seq, "confirm", EventTarget(step="seed_admit", unit="cell", key=key,
                                                              book=key.split(":")[0], page=pg, col=col, slot=slot),
                      payload, source_format="server", ts=ts, actor=actor)


@pytest.mark.parametrize("payload", [AI_NOCHAR, {"v": "nochar_ack", "level": "human", "by": "sheldon", "channel": "web_vote"}])
def test_nochar_ack_not_in_crop_exclusions(tmp_path, payload):
    lst = tmp_path / "crop_exclusions.jsonl"
    res = crop_exclude([(_confirm("vol05:1:1:1", payload, actor="model" if payload["level"] == "ai" else "user"), None)],
                       list_path=str(lst))
    assert res.added == 0
    assert not lst.exists() or lst.read_text(encoding="utf-8").strip() == ""


def test_ai_nochar_ack_gives_no_char_no_nochar_and_keeps_old_char(tmp_path):
    log = EventLog(tmp_path / "fb")
    human = {"level": "human", "by": "sheldon", "channel": "web_vote"}
    log.append([_confirm("bk:1:1:1", {"v": "confirm", "shape": "王", **human}, ts="2026-10-01T00:00:00Z"),
                _confirm("bk:1:1:1", AI_NOCHAR, seq=2, actor="model"),        # 已有字的格：AI 判无字不清字
                _confirm("bk:1:1:2", AI_NOCHAR, seq=3, actor="model"),        # 没字的格：AI 判无字不出 □
                _confirm("bk:1:1:3", {"v": "figure", **human}, seq=4)])       # 对照：人判图片格照旧记进 nochar
    nc: dict = {}
    out = human_chars("bk", log, stale={}, bind=False, by_u="prefer", nochar=nc)   # 同 collect current_figures 的调法
    assert out == {"bk:1:1:1": "王"}
    assert set(nc) == {"bk:1:1:3"}                     # nochar_ack 不当图形／非字记，collect 的 current_figures 看不到它


def test_figure_want_never_blanks_nochar_ack():
    """防御：即便 nochar 里混进 nochar_ack，collect 也只出说明、不写 □。"""
    want, notes = C.figure_want({"1:1:2": "票"}, {"1:1:2": {"v": "nochar_ack"}}, {})
    assert want == {} and len(notes) == 1 and "nochar_ack" in notes[0]
