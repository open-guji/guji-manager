"""网站精校票存 text_decision（Worker v0.1.37，12-13 Sheldon）：web_inbox.fetch("cellreview") 合并读两处，同键取新。"""
from __future__ import annotations

import pytest

from guji_manager.feedback import web_inbox as WI


BOOK = "995ejelvk0"


def row(seq, key, ts, char, voter="KPMPK8HK", ws=BOOK, id_=None):
    vote = {"v": 1, "book": BOOK, "vol": "003", "a": "100:9:10", "u": 5136, "item": key.split(":")[3], "ver": 1, "choice": "char", "char": char,
            "voter": voter, "role": "admin", "ts": ts}
    return {"id": id_ or f"{key}~{ts}", "ws": ws, "seq": seq, "source": "web_ballot", "level": "reader", "extra": {"_vote": vote, "_key": key}}


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def iter_ballots(self, ws, since_seq=0):
        self.calls.append((ws, since_seq))
        yield from (r for r in self.rows if r["ws"] == ws and r["seq"] > since_seq)


def test_ballots_become_inbox_rows_latest_per_key():
    k = f"cr:i:{BOOK}:pi_aaaaaaaaaaaa:KPMPK8HK"
    fc = FakeClient([row(10, k, 100, "甲"), row(11, k, 200, "乙"), row(12, f"cr:i:{BOOK}:pi_bbbbbbbbbbbb:KPMPK8HK", 150, "丙")])
    rows, top = WI.fetch_ballots(BOOK, client=fc)
    by = {r["key"]: r for r in rows}
    assert len(rows) == 2 and by[k]["value"]["char"] == "乙"            # 同键只留最新一张
    assert by[k]["value"]["_td"] == {"ws": BOOK, "id": f"{k}~200"}
    assert by[k]["kind"] == "cellreview" and by[k]["book"] == BOOK and by[k]["ts"] == 200
    assert top == WI.BALLOT_SEQ_BASE + 12
    assert fc.calls == [(BOOK, 0)]


def test_after_cursor_and_dianben_ws_is_book_id():
    """12-18 殿本中心库工作区改名为书 ID：读票直接用 96mid1ogzk，不再折回 siku-zongmu；旧名 siku-zongmu 折成新名。"""
    fc = FakeClient([row(5, f"cr:i:96mid1ogzk:pi_aaaaaaaaaaaa:KPMPK8HK", 1, "甲", ws="96mid1ogzk"), row(9, f"cr:i:96mid1ogzk:pi_bbbbbbbbbbbb:KPMPK8HK", 2, "乙", ws="96mid1ogzk")])
    rows, top = WI.fetch_ballots("96mid1ogzk", after=WI.BALLOT_SEQ_BASE + 5, client=fc)
    assert fc.calls == [("96mid1ogzk", 5)] and [r["value"]["char"] for r in rows] == ["乙"] and top == WI.BALLOT_SEQ_BASE + 9


def test_fetch_cellreview_merges_inbox_and_ballots_newest_wins(monkeypatch):
    k = f"cr:i:{BOOK}:pi_aaaaaaaaaaaa:KPMPK8HK"
    old = [{"seq": 3, "kind": "cellreview", "key": k, "book": BOOK, "ts": 100, "value": {"char": "旧", "ts": 100}},
           {"seq": 4, "kind": "cellreview", "key": f"cr:i:{BOOK}:pi_cccccccccccc:KPMPK8HK", "book": BOOK, "ts": 50, "value": {"char": "仅旧", "ts": 50}},
           {"seq": 5, "kind": "cellreview", "key": f"cr:r1:{BOOK}:1:2:3:abc", "book": BOOK, "ts": 5, "value": {"char": "批号票", "ts": 5}}]
    monkeypatch.setattr(WI, "_fetch_inbox", lambda *a, **kw: (list(old), 5))
    fc = FakeClient([row(10, k, 200, "新")])
    real = WI.fetch_ballots
    monkeypatch.setattr(WI, "fetch_ballots", lambda book="", after=0, token_env=None, client=None: real(book, after, token_env, fc))
    rows, top = WI.fetch("cellreview", BOOK)
    by = {r["key"]: r["value"]["char"] for r in rows}
    assert by == {k: "新", f"cr:i:{BOOK}:pi_cccccccccccc:KPMPK8HK": "仅旧", f"cr:r1:{BOOK}:1:2:3:abc": "批号票"}
    assert top == WI.BALLOT_SEQ_BASE + 10


def test_ballot_tops_keys_by_ws_book_id_and_uses_seq_base():
    from guji_manager.feedback import web_inbox as W
    got = W.ballot_tops([("96mid1ogzk", 120), ("995ejelvk0", 7), ("", 9), ("x", None)])
    assert got == {"96mid1ogzk": W.BALLOT_SEQ_BASE + 120, "995ejelvk0": W.BALLOT_SEQ_BASE + 7, "x": W.BALLOT_SEQ_BASE}


def test_land_web_cursors_merge_web_inbox_and_ballots(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import land_web_loop as L
    from guji_manager import land_web as LW
    from guji_manager.feedback import web_inbox as W

    class DB:
        def read(self, sql, params):
            if "text_decision" in sql:
                return ["ws", "m"], [("96mid1ogzk", 5), ("newbook001", 2)]
            return ["book", "s"], [("96mid1ogzk", 100), ("995ejelvk0", 50)]
    monkeypatch.setattr(LW, "_d1", lambda: DB())
    cur = L.cursors()
    assert cur["96mid1ogzk"] == W.BALLOT_SEQ_BASE + 5      # 同书取大：票在 text_decision 的盖过 web_inbox 旧号
    assert cur["995ejelvk0"] == 50                          # 只在 web_inbox
    assert cur["newbook001"] == W.BALLOT_SEQ_BASE + 2       # 新书只在 text_decision 也要纳入


def test_old_ws_name_folds_to_book_id():
    fc = FakeClient([])
    WI.fetch_ballots("siku-zongmu", client=fc)
    assert fc.calls == [("96mid1ogzk", 0)]
