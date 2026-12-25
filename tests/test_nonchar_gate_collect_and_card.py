"""非字票闸的两条链路验证（GM2 12-25，应总管／ZM 要求）：
①collect 的 AI 候选走 nonchar_held_cells + 真实的「按框重切」判断：没重切拦、框移了放、框没动仍拦；
②land-web 路径：u 重切后 AI 字仍要过「开着的待审卡」这道——卡在 AI 裁定之后动过就不落，卡早于 AI 裁定才照落。
注意：这里没有整段驱动 collect._collect_book（它要整套工作区），collect 里那段只是把候选交给 nonchar_held_cells。"""
import json
from collections import Counter


def _data(tmp_path, u=7):
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    rows = [{"kind": "seg_defect", "level": "human", "u": u, "cell_key": "3:5:1:1", "ts": "2026-12-10T00:00:00Z"}]
    (d / "3.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return {"pages": [{"columns": [{"cells": [{"a": "5:1:1", "u": u}]}]}]}


def _ledger(monkeypatch, second_box):
    import guji_manager.cell_ref as CR
    import guji_manager.uid.ledger as LB

    def line(ts, sha, box):
        return {"page": "5", "ts": ts, "cells_sha": sha, "map": {"3:5:1:1": 7}, "boxes": {"3:5:1:1": box}}

    class Led:
        lines = [line("2026-12-01", "a+x", [10, 10, 50, 50]), line("2026-12-20", "b+x", second_box)]
    monkeypatch.setattr(CR, "_ledger", lambda b: Led())
    monkeypatch.setattr(LB, "ledger_book_name", lambda v: v)
    monkeypatch.setattr(LB, "is_view", lambda d: False)


def test_collect_ai_candidates_held_until_box_really_recut(tmp_path, monkeypatch):
    from guji_manager import human_follow as H
    doc = _data(tmp_path)
    ai = {"5:1:1": ("㕘", "AI文意/g")}
    _ledger(monkeypatch, [10, 10, 50, 50])                      # 账里多一行但框没动：不算重切
    assert list(H.nonchar_held_cells(tmp_path, "3", doc, list(ai))) == ["5:1:1"]
    _ledger(monkeypatch, [11, 12, 50, 51])                      # 变化不超过 3 像素：仍不算
    assert list(H.nonchar_held_cells(tmp_path, "3", doc, list(ai))) == ["5:1:1"]
    _ledger(monkeypatch, [10, 40, 50, 50])                      # 框真的变了：放行（再由别的闸管）
    assert H.nonchar_held_cells(tmp_path, "3", doc, list(ai)) == {}


def test_recut_ai_char_still_blocked_by_card_opened_after_ai_ruling():
    """u 重切后 AI 字过了非字票闸，仍要过开着的待审卡：卡在 AI 裁定之后开／重开／动过就不落（ZM：殿本 43 u130 的㕘）。"""
    from guji_manager import land_web as L
    v = {"_vol": "43", "u": 130, "_level": "ai", "char": "㕘", "vol": "43", "a": "1:9:20", "item": "x",
         "choice": "confirm", "ts": 1797724800000}   # 毫秒（事件票的 ts）
    nc = {("43", 130): [{"kind": "seg_defect", "ts": "2026-12-10T00:00:00Z", "page": 1}]}
    after = {("43", 130): {"id": "card1", "t": "2026-12-22T00:00:00Z"}}
    slow, rows = Counter(), []
    ok = L.route_event_vote(dict(v), {}, {}, {"43": {130}}, after, {}, slow, rows, nc, lambda vol, pg, ts: True)
    assert ok is False and any("待审卡" in k for k in slow)              # 重切了，但卡在 AI 之后动过：卡挡住
    before = {("43", 130): {"id": "card1", "t": "2026-12-01T00:00:00Z"}}
    ok2 = L.route_event_vote(dict(v), {}, {}, {"43": {130}}, before, {}, Counter(), [], nc, lambda vol, pg, ts: True)
    assert ok2 is True                                                  # 卡早于 AI 裁定：这道不挡（批已复核时照落，是现行设计）


def test_collect_ai_card_held_u130_timeline_and_normal_release():
    """collect 的 AI 落字也过开着的待审卡这道（与 land-web 同一函数 card_blocks_ai）：
    殿本 43 u130：AI 12-23 09:19Z 判㕘，卡 12-25 03:08Z 之后动过 → 拦；卡早于 AI 裁定、没有卡的格 → 照常放行（不误拦）。"""
    from guji_manager import collect as C
    char = {"pages": [{"columns": [{"cells": [{"a": "1:9:20", "u": 130}, {"a": "1:9:21", "u": 131}, {"a": "1:9:22", "u": 132}]}]}]}
    ai = {"1:9:20": ("㕘", "AI"), "1:9:21": ("甲", "AI"), "1:9:22": ("乙", "AI")}
    ts = {"1:9:20": "2026-12-23T09:19:00Z", "1:9:21": "2026-12-23T09:19:00Z", "1:9:22": "2026-12-23T09:19:00Z"}
    cards = {("43", 130): {"id": "pi_6bcad91880d3", "t": "2026-12-25T03:08:00Z"},     # AI 之后动过：拦
             ("43", 131): {"id": "pi_old", "t": "2026-12-01T00:00:00Z"}}                # 早于 AI：放（132 没卡也放）
    got = C.ai_card_held(ai, char, "43", "96mid1ogzk", lambda: ts, open_cards_fn=lambda us: cards)
    assert list(got) == ["1:9:20"] and "pi_6bcad91880d3" in got["1:9:20"]
    # 读不到卡：这批全不落（原因空串）
    def boom(us):
        raise RuntimeError("读不到")
    assert C.ai_card_held(ai, char, "43", "x", lambda: ts, open_cards_fn=boom) == {k: "" for k in ai}
    # AI 裁定时间读不出：有卡的格不落（分不清）
    assert list(C.ai_card_held(ai, char, "43", "x", lambda: {}, open_cards_fn=lambda us: cards)) == ["1:9:20", "1:9:21"]


def test_collect_ai_card_held_uses_decision_events_when_ruling_ts_missing(tmp_path):
    """AI 字来自 evt_ 放行行（裁定库里没有时间）：取决定表里 level=ai 事件的 ts；卡早于放行行照落、晚于放行行才拦（GM4 12-25 复审）。"""
    import json
    from guji_manager import collect as C
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    rows = [{"kind": "confirm", "level": "ai", "u": 131, "ts": "2026-12-24T00:00:00Z", "value": "甲"},
            {"kind": "confirm", "level": "ai", "u": 130, "ts": "2026-12-24T00:00:00Z", "value": "乙"}]
    (d / "43.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    char = {"pages": [{"columns": [{"cells": [{"a": "1:9:20", "u": 130}, {"a": "1:9:21", "u": 131}]}]}]}
    ai = {"1:9:20": ("乙", "AI"), "1:9:21": ("甲", "AI")}
    cards = {("43", 130): {"id": "late", "t": "2026-12-25T00:00:00Z"},      # 放行行之后：拦
             ("43", 131): {"id": "early", "t": "2026-12-20T00:00:00Z"}}     # 放行行之前：放（先开卡、后由 AI 放行，正常流程）
    got = C.ai_card_held(ai, char, "43", "x", lambda: {}, open_cards_fn=lambda us: cards, data=tmp_path)
    assert list(got) == ["1:9:20"] and "late" in got["1:9:20"]
