"""夹注半格 AI 放行补 §25 第二证据（GM3 12-27，0.8.199）：只凭整理本／机器首选同字不放；文意两路高把握同字且＝整理本字才放。"""
from guji_manager.ai_hold import jiazhu_ai_allowed

CTX = {"L": "前文前文前文", "R": "后文后文后文"}
R2 = [{"char": "傳", "conf": "high"}, {"char": "傳", "conf": "high"}]


def p(**kw):
    return {"ctx": CTX, "ref": "傳", "machine": "傳", "cand": "傅傳", "basis": "wenyi_2lu", "routes": R2, **kw}


def test_two_route_wenyi_plus_ref_passes():
    assert jiazhu_ai_allowed("傳", p(), variants=frozenset())[0]


def test_ref_only_no_longer_enough():
    ok, why = jiazhu_ai_allowed("傳", p(basis="wenyi_majority", routes=[]), variants=frozenset())
    assert not ok and "§25" in why


def test_machine_only_not_enough():
    assert not jiazhu_ai_allowed("傳", p(ref="", basis="x", routes=[]), variants=frozenset())[0]


def test_mid_or_both_or_name_route_fails():
    for bad in ({"char": "傳", "conf": "mid"}, {"char": "傳", "conf": "high", "both": True}, {"char": "傳", "conf": "high", "isname": True}, {"char": "傅", "conf": "high"}):
        assert not jiazhu_ai_allowed("傳", p(routes=[R2[0], bad]), variants=frozenset())[0]


def test_ai_not_ref_fails():
    assert not jiazhu_ai_allowed("傳", p(ref="傅"), variants=frozenset())[0]


def test_no_ctx_still_fails():
    assert not jiazhu_ai_allowed("傳", p(ctx={}), variants=frozenset())[0]
