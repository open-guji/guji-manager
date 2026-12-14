# -*- coding: utf-8 -*-
"""冷启动种子（source=cold_start_char_card）不算对该格上下文的人裁：AI 放行查「有人裁」时不被它压（GM4 12-06、用户 12-10 定；GM3 12-14）。"""
from types import SimpleNamespace as NS

from guji_manager.feedback import web_votes as WV
from guji_manager.feedback.levels import is_seed_event
import guji_manager.u_stamp as US


def _e(i, key, ts, **pl):
    e = NS(id=i, kind="confirm", target=NS(key=key, unit="cell", anchor=None), ts=ts, batch="b", seq=i, actor="user",
           payload={"v": "confirm", "level": "human", "shape": "天", **pl})
    return e


def test_seed_counted_by_default_but_dropped_for_ai_release(monkeypatch):
    monkeypatch.setattr(US, "current_cell", lambda d: d["cell"])
    seed = _e(1, "1:3:2:1", 1, source="cold_start_char_card")
    human = _e(2, "1:3:2:2", 1)
    assert is_seed_event(seed) and not is_seed_event(human)
    both = [seed, human]
    assert set(WV.latest_human(both)) == {"1:3:2:1", "1:3:2:2"}                      # 缺省：待审扣除等读口不变
    assert set(WV.latest_human(both, include_seed=False)) == {"1:3:2:2"}              # AI 放行：种子不压


def test_real_human_after_seed_still_holds(monkeypatch):
    monkeypatch.setattr(US, "current_cell", lambda d: d["cell"])
    seed = _e(1, "1:3:2:1", 1, source="cold_start_char_card")
    human = _e(2, "1:3:2:1", 5, shape="夭")
    got = WV.latest_human([seed, human], include_seed=False)
    assert got["1:3:2:1"].payload["shape"] == "夭"
