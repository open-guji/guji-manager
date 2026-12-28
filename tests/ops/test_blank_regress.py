from guji_manager.ops import blank_regress as B


def _doc(cells):
    return {"pages": [{"page": 1, "columns": [{"cells": [{"u": u, "c": c, "a": f"1:1:{u}"} for u, c in cells]}]}]}


def test_regressed_only_char_to_blank_same_u():
    old = _doc([(1, "恭"), (2, "□"), (3, "甲"), (4, "乙")])
    new = _doc([(1, "□"), (2, "□"), (3, "甲"), (5, "□")])
    assert [r["u"] for r in B.regressed(old, new)] == [1]            # 2 本来就是 □，4 被删，5 是新增


def test_no_card_filters_open_cards_and_nochar():
    found = {"31": [{"u": 1, "a": "a", "page": 1, "old": "恭"}, {"u": 2, "a": "b", "page": 1, "old": "甲"}, {"u": 3, "a": "c", "page": 1, "old": "乙"}]}
    rows = B.no_card("w", found, cards_fn=lambda us: {("31", 1)}, nochar_fn=lambda names: {("31", 2)})
    assert [r["u"] for r in rows] == [3]
