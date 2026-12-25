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
