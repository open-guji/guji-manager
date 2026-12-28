from guji_manager import ai_hold


def _p(m1, m2):
    r = lambda m: {"char": "己", "conf": "high", "model": m}
    return {"ctx": {"L": "前文四字", "R": "后文四字"}, "ref": "己", "basis": "wenyi_2lu", "routes": [r(m1), r(m2)], "cand": "己已"}


def test_same_model_two_routes_not_allowed():
    ok, why = ai_hold.jiazhu_ai_allowed("己", _p("claude-sonnet-5-5", "claude-sonnet-5-5"), variants=frozenset())
    assert not ok and "同一个模型" in why


def test_different_models_allowed():
    ok, _ = ai_hold.jiazhu_ai_allowed("己", _p("claude-sonnet-5-5", "claude-opus-5-6"), variants=frozenset())
    assert ok


def test_no_model_info_unchanged():
    ok, _ = ai_hold.jiazhu_ai_allowed("己", _p("", ""), variants=frozenset())
    assert ok
