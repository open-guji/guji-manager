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


def test_gate_blocks_and_waive(monkeypatch, tmp_path):
    from guji_manager import waive as W
    from guji_manager.ops import blank_regress as B
    rows = [{"u": 5, "a": "1:1:1:1", "page": 1, "old": "甲"}]
    monkeypatch.setattr(B, "find", lambda ws, o, n, r: {"01": rows})
    monkeypatch.setattr(B, "no_card", lambda ws, f: [{"册": "01", **rows[0]}])
    monkeypatch.setattr(W, "reason", lambda g: "")
    why, got = B.gate(tmp_path, "ws", "a", "b", tmp_path / "x.tsv")
    assert why and "blank_regress_waive" in why and len(got) == 1 and (tmp_path / "x.tsv").exists()
    monkeypatch.setattr(W, "reason", lambda g: "已核 GUJI-1")
    assert B.gate(tmp_path, "ws", "a", "b")[0] is None


def test_gate_unreadable_db_is_not_pass(monkeypatch, tmp_path):
    from guji_manager import waive as W
    from guji_manager.ops import blank_regress as B
    monkeypatch.setattr(B, "find", lambda ws, o, n, r: {"01": [{"u": 1}]})
    def boom(ws, f): raise RuntimeError("db")
    monkeypatch.setattr(B, "no_card", boom)
    monkeypatch.setattr(W, "reason", lambda g: "")
    assert B.gate(tmp_path, "ws", "a", "b")[0]
