"""取上下文：按 u 找格；夹注格 a／b 后缀（QTW 12-22 真例 086:21:9:4a u4185）、上下文太少、u 与格号对不上都不送判。"""
from guji_manager.ctx_window import window

# 全唐文式书文：格号不带 a／b 后缀
SEQ = [{"a": f"21:9:{i}", "c": c, "u": 4180 + i} for i, c in enumerate("某年月日奏請紀事于朝廷", 1)]


def test_by_u_finds_cell_even_when_cell_key_has_ab_suffix():
    w, why = window(SEQ, u=4185, cell="086:21:9:5a")           # 夹注格 5a，书文里是 21:9:5
    assert w and why is None and w["cur"] == "奏" and w["L"].endswith("日") and w["R"].startswith("請") and w["how"] == "u"


def test_real_case_086_21_9_4a_not_empty_context():
    w, why = window(SEQ, u=4184, cell="086:21:9:4a")
    assert w and w["L"] and w["R"]


def test_by_cell_only_with_suffix_not_found_is_refused():
    w, why = window(SEQ, cell="086:21:9:4a")                    # 没 u、书文又没后缀 → 以前就是这样取空
    assert w is None and "按 u 取" in why


def test_suffix_fallback_only_when_original_char_matches():
    w, _ = window(SEQ, cell="086:21:9:4a", expect="日")
    assert w and w["cur"] == "日" and "退路" in w["how"]
    w, why = window(SEQ, cell="086:21:9:4a", expect="紀")
    assert w is None


def test_u_and_cell_mismatch_refused():
    w, why = window(SEQ, u=4185, cell="086:21:9:9")
    assert w is None and "对不上" in why


def test_too_little_context_refused():
    tiny = [{"a": "1:1:1", "c": "已", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2}]
    w, why = window(tiny, u=1, cell="x:1:1:1")
    assert w is None and "上下文太少" in why


def test_missing_u_refused():
    assert window(SEQ, u=999, cell="x:21:9:4")[0] is None
