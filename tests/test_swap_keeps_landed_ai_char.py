"""换包（swap.booktext.merge_chars）不把已落的 AI 字还原成包里的原字（GUJI-886 仅登记格模式的前提，GM3 12-27）。"""
from guji_manager.swap import booktext as B


def _mk(chars):
    return {"pages": [{"columns": [{"cells": [{"a": f"1:1:{i}", "c": c} for i, c in enumerate(chars)]}]}]}


def test_merge_chars_keeps_landed_ai_chars():
    old, new = _mk(["允", "尤", "夭", "甲", "□"]), _mk(["尤", "尤", "天", "甲", "□"])
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}"} for i in range(5)]
    rep = B.merge_chars(old, new, rows, backed_u={}, held_ruling={})
    assert [x["c"] for x in new["pages"][0]["columns"][0]["cells"]] == ["允", "尤", "夭", "甲", "□"]
    assert len(rep["keep_text"]) == 2
