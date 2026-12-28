"""AI 不改书文现字挡下的格 → 待审卡（ai_ow_cards，GM2 12-27）：计划、去重、限量、补候选、殿本写库锁。"""
from __future__ import annotations

import types

from guji_manager import ai_ow_cards as W


def _h(vol="21", a="1:2:3", u=100, cur="甲", new="乙", batch="b1"):
    return {"vol": vol, "a": a, "u": u, "cur": cur, "new": new, "batch": batch, "why": "x"}


def _item(id_, u, state="open", src="human:x", note="", cands=None):
    doc = {"note": note}
    if cands:
        doc["cands"] = {"by": "t", "list": [{"c": c, "fam": c, "p": None, "src": {}} for c in cands], "top": 2}
    return {"id": id_, "u": u, "cell": "1:2:3", "state": state, "src": src, "doc": doc}


def test_plan_open_cand_skip():
    held = [_h(u=1), _h(u=2, a="1:2:4"), _h(u=3, a="1:2:5"), _h(u=4, a="1:2:6"), _h(u=5, a="1:2:7"), _h(u=1)]  # 末项重复
    items = {"21": [_item("pi_2", 2, cands=["甲"]),                                                   # u2 有开着的卡，缺候选乙 → 补
                    _item("pi_4", 4, state="resolved", src=W.SRC, note="AI（批 b1）想把书文现字「甲」改成「乙」，…"),   # u4 同 AI 字被关过 → 不再开
                    _item("pi_5", 5, cands=["甲", "乙"])]}                                            # u5 候选里已有 → 跳过
    p = W.plan(held, items, {("21", 3)})                                                              # u3 已答
    assert [h["u"] for h in p["open"]] == [1]
    assert [(h["u"], h["item"]) for h in p["cand"]] == [(2, "pi_2")]
    assert p["skip"] == {"已有用户／人裁作答": 1, "同格同一 AI 字的旧卡已关／撤／结了": 1, "已有开着的卡，候选里已有": 1}
    assert not p["alarm"]


def test_plan_other_ai_char_after_closed_card_opens_again():
    items = {"21": [_item("pi_4", 4, state="resolved", src=W.SRC, note="…改成「丙」，…")]}
    assert [h["u"] for h in W.plan([_h(u=4)], items, set())["open"]] == [4]


def test_plan_cap_alarm():
    held = [_h(u=i, a=f"1:2:{i}") for i in range(1, 36)]
    p = W.plan(held, {}, set(), cap=30)
    assert len(p["open"]) == 30 and p["over_cap"] == 5 and p["alarm"]


def test_plan_not_a_change():
    assert W.plan([_h(cur="甲", new="甲"), _h(cur="", new="乙", u=9)], {}, set())["skip"] == {"不是改现字": 2}


def test_merge_cand():
    doc = {"cands": {"by": "t", "list": [{"c": "甲", "fam": "甲", "p": None, "src": {}}], "top": 1}}
    c = W.merge_cand(doc, "乙", "x")
    assert [x["c"] for x in c["list"]] == ["甲", "乙"] and c["top"] == 1
    assert W.merge_cand({"cands": c}, "乙", "x") is None
    assert [x["c"] for x in W.merge_cand({}, "乙", "x")["list"]] == ["乙"]


def test_run_dry_and_dianben_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "_pull_items", lambda ws, wsd, home, vol, names: (vol, []))
    import guji_manager.review.answers as A
    monkeypatch.setattr(A, "answers_by_u", lambda ws, book, us, run: {})
    called = []
    monkeypatch.setattr(W, "_apply", lambda *a, **k: called.append(1) or [])
    r = W.run("wsX", "wsX", [_h()], tmp_path, apply=False, answers_run=lambda s: [])
    assert [h["u"] for h in r["plan"]["open"]] == [100] and not called
    r = W.run("wsX", "wsX", [_h()], tmp_path, apply=True, answers_run=lambda s: [])
    assert called == [1]
    called.clear()
    r = W.run("96mid1ogzk", "96mid1ogzk", [_h()], tmp_path, apply=True, answers_run=lambda s: [])
    assert not called and r["manual"] is True and len(r["plan"]["open"]) == 1


def test_run_unreadable_answers_means_not_open(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "_pull_items", lambda ws, wsd, home, vol, names: (vol, []))
    import guji_manager.review.answers as A

    def boom(*a, **k):
        raise RuntimeError("库读不到")
    monkeypatch.setattr(A, "answers_by_u", boom)
    r = W.run("wsX", "wsX", [_h()], tmp_path, apply=False, answers_run=lambda s: [])
    assert r["plan"]["open"] == [] and r["problems"]
