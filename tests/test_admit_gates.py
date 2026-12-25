import sqlite3
from types import SimpleNamespace as NS

import pytest

from guji_manager import _cv, follow_mark as fm
from guji_manager.feedback import admit_gates as G


class FakeDB:
    def __init__(self, _p):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("CREATE TABLE glyphs(glyph_id, char); CREATE TABLE exemplars(instance_id, glyph_id);"
                                "INSERT INTO glyphs VALUES (1,'垂'); INSERT INTO exemplars VALUES ('i1',1); INSERT INTO glyphs VALUES (2,'𬺢');")

    def close(self):
        pass


def _ev(i, ch, book="02", u=1):
    return NS(id=i, payload={"shape": ch}, target=NS(book=book, anchor={"u": u}, key=f"{book}:1:1:{u}"))


@pytest.fixture(autouse=True)
def _fake(monkeypatch):
    monkeypatch.setattr(_cv, "GlyphDB", FakeDB)
    monkeypatch.setattr(_cv, "glyph_db_path", lambda p=None: "x")
    monkeypatch.setattr(G, "allowed_first_time", lambda ws=None: set())
    monkeypatch.setattr(fm, "_list_text", lambda: "ws1\t2\t99\t批\t备注\n")


def test_first_time_blocked_and_allowed():
    pairs = [(_ev("e1", "垂"), None), (_ev("e2", "𬺢", u=2), None)]
    ok, why = G.gate(pairs, None, ws="ws1")
    assert [e.id for e, _ in ok] == ["e1"] and why["e2"].startswith(G.FIRST_TIME)
    ok, why = G.gate(pairs, None, ws="ws1", allow={"𬺢"})            # 放行后下一次就能入库
    assert [e.id for e, _ in ok] == ["e1", "e2"] and not why


def test_follow_cell_blocked():
    ok, why = G.gate([(_ev("e1", "垂", u=99), None)], None, ws="ws1")
    assert not ok and why == {"e1": G.FOLLOW}
    ok, why = G.gate([(_ev("e1", "垂", u=99), None)], None, ws="other")   # 名单按 ws 认
    assert ok


def test_follow_list_unreadable_is_error(monkeypatch):
    monkeypatch.setattr(fm, "_list_text", lambda: "")
    with pytest.raises(RuntimeError):
        G.gate([(_ev("e1", "垂"), None)], None, ws="ws1")
