"""换包（swap.booktext.merge_chars）不把已落的 AI 字还原成包里的原字（GUJI-886 仅登记格模式的前提，GM3 12-27）。"""
from guji_manager.swap import booktext as B


def _mk(chars):
    return {"pages": [{"columns": [{"cells": [{"a": f"1:1:{i}", "c": c} for i, c in enumerate(chars)]}]}]}


def test_merge_chars_keeps_landed_ai_chars():
    old, new = _mk(["允", "尤", "夭", "甲", "□"]), _mk(["尤", "尤", "天", "甲", "□"])
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}"} for i in range(5)]
    rep = B.merge_chars(old, new, rows)
    assert [x["c"] for x in new["pages"][0]["columns"][0]["cells"]] == ["允", "尤", "夭", "甲", "□"]
    assert len(rep["keep_text"]) == 2


def test_unbacked_ai_blocks_blank_fill_even_when_pack_char_differs():
    """书文 □、该 u 有没依据的 AI 字：包字＝AI 字拦（ai_unbacked），包字与 AI 字不同也拦（ai_unbacked_diff，12-27 GM2）。"""
    old = {"pages": [{"columns": [{"cells": [{"a": f"1:1:{i}", "c": "□", "u": 10 + i} for i in range(3)]}]}]}
    new = {"pages": [{"columns": [{"cells": [{"a": "1:1:0", "c": "太", "u": 10}, {"a": "1:1:1", "c": "遣", "u": 11}, {"a": "1:1:2", "c": "大", "u": 12}]}]}]}
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}"} for i in range(3)]
    rep = B.merge_chars(old, new, rows, unbacked_ai={10: "太", 11: "太"})
    cs = [c["c"] for c in new["pages"][0]["columns"][0]["cells"]]
    assert cs[0] == "□" and cs[1] == "□"           # 同字拦、异字也拦
    assert cs[2] != "□"                             # 没有无依据 AI 字的格照旧
    assert len(rep["ai_unbacked"]) == 1 and len(rep["ai_unbacked_diff"]) == 1
