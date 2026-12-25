"""ai_hold.backing_verdict：整理本同字／机器首选同字能不能收（补依据命令、到期干跑、首发检查共用，CV0 12-25 定稿）。"""
from guji_manager.ai_hold import backing_verdict as V

VAR = lambda a, b: {a, b} == {"衞", "衛"}      # noqa: E731
TJP = lambda a, b: {a, b} == {"刻", "克"}      # noqa: E731
kw = dict(variant=VAR, tongjia_chars=frozenset("刻克"), tongjia_pair=TJP)


def test_plain_same_char_ok():
    assert V("整理本同字", "甲", "乙", "甲", "丙", ["丙", "丁"], **kw)["ok"]
    assert V("机器首选同字", "甲", "乙", "丙", "甲", ["甲"], **kw)["ok"]
    assert not V("整理本同字", "甲", "乙", "丙", "甲", [], **kw)["ok"]          # 整理本字不是 AI 字


def test_variant_in_cands_only_landed_machine_first_kept():
    r = V("机器首选同字", "衞", "衞", "衞", "衞", ["衞", "衛"], **kw)
    assert r["ok"] and r["landed_only"]                                      # 已落＝AI 字＝机器首选：只保留不新放
    assert not V("机器首选同字", "衞", "衛", "衞", "衞", ["衞", "衛"], **kw)["ok"]   # 现字不是 AI 字：新放不收
    assert not V("机器首选同字", "衞", "", "衞", "衞", ["衞", "衛"], **kw)["ok"]     # 未首发（无现字）：不适用
    assert not V("整理本同字", "衞", "衞", "衞", "衞", ["衞", "衛"], **kw)["ok"]     # 整理本同字没有例外


def test_tongjia_char():
    assert not V("整理本同字", "刻", "刻", "刻", "刻", ["刻"], **kw)["ok"]
    assert not V("机器首选同字", "刻", "克", "刻", "刻", ["刻"], **kw)["ok"]         # 新放不收
    r = V("机器首选同字", "刻", "刻", "刻", "刻", ["刻", "克"], **kw)
    assert r["ok"] and r["landed_only"]


def test_other_classes_untouched():
    assert V("文意", "刻", "克", None, None, None, **kw)["ok"]
