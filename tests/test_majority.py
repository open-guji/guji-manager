from types import SimpleNamespace as NS

from guji_manager.feedback import majority as M


def T(*cs):
    return [{"char": c, "conf": "mid"} for c in cs]


def row(cell="28:5:7:6", u=1, trials=None, group="jys"):
    return {"book": "28", "cell": cell, "u": u, "group": group, "trials": trials if trials is not None else T("己", "己", "已")}


def test_decide_thresholds():
    assert M.decide(T("己", "己", "已"))[0] == "己"
    assert M.decide(T("己", "己", "己"))[0] == "己"
    ch, v, why = M.decide(T("己", "已"))
    assert ch is None and "不足 3" in why
    ch, v, why = M.decide(T("己", "已", "巳"))
    assert ch is None and "并列" in why
    ch, v, why = M.decide(T("己", "己", "已", "巳"))       # 2/4 不到 2/3
    assert ch is None and "2/3" in why
    assert M.decide(T("己", "己", ""))[0] == "己"            # 空票占总数：2/3 刚好够
    assert M.decide(T("己", "", ""))[0] is None              # 1/3 不够


def test_exact_codepoints_not_folded():
    ch, v, why = M.decide(T("己", "已", "已"))
    assert ch == "已"
    ch, v, why = M.decide(T("𭔃", "寄", "寄"))
    assert ch == "寄" and v == {"𭔃": 1, "寄": 2}


def test_plan_skips_human_and_ai_pin_and_other_groups():
    human = NS(payload={"level": "human", "v": "confirm"}, kind="confirm", actor="user", batch="H-x")
    ai = NS(payload={"level": "ai", "v": "confirm"}, kind="confirm", actor="model", batch="zm-ai")
    rows = [row("28:1:1:1", 1), row("28:1:1:2", 2), row("28:1:1:3", 3), row("28:1:1:4", 4, group="ry"),
            row("28:1:1:5", 5, trials=T("己", "已")), row("28:1:1:6", 6, trials=T("日", "日", "日")), row("28:1:1:7", 7),
            row("28:1:1:7", 7)]
    ok, sk = M.plan(rows, {"28:1:1:2": human, "28:1:1:3": ai})
    assert [r["u"] for r, _, _ in ok] == [1, 7]
    why = {r["u"]: w for r, w in sk}
    assert "人裁" in why[2] and "AI 钉" in why[3] and "不在多数票授权组" in why[4] and "不足" in why[5]
    assert "不在 jys 组" in why[6]


def test_build_event_shape():
    r = row(u=9)
    ev = M.build_event(r, "己", {"己": 2, "已": 1}, batch="M-t", seq=1, source_rev=4, ts="2026-12-04T00:00:00Z")
    p = ev.payload
    assert ev.kind == "confirm" and ev.target.step == "char_decide" and ev.target.unit == "cell"
    assert ev.target.anchor == {"u": 9, "v": 1, "source_rev": 4}
    assert p["v"] == "confirm" and p["shape"] == "己" and p["level"] == "ai" and p["channel"] == "llm"
    assert p["release"] == "majority" and p["admit_ok"] is False and p["low_conf"] is True
    assert p["group"] == "jys" and p["votes"] == {"己": 2, "已": 1} and "source" not in p
    from guji_manager.feedback.levels import event_level
    assert event_level(ev) == "ai"
