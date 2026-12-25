"""12-25：事件载荷 ctx 是字符串（殿本 AI 批有这种事件）时，夹注半格 AI 放行判断不崩，按没带上下文处理（不放）。"""
from guji_manager import ai_hold


def test_ctx_string_does_not_crash():
    ok, why = ai_hold.jiazhu_ai_allowed("己", {"ctx": "前文后文"})
    assert ok is False and "上下文" in why


def test_ctx_dict_still_works_without_context():
    ok, why = ai_hold.jiazhu_ai_allowed("己", {"ctx": {"L": "", "R": ""}})
    assert ok is False
