import sqlite3
from types import SimpleNamespace as NS

from guji_manager import _cv
from guji_manager.ops import admit_cells as A


class FakeDB:
    def __init__(self, _p):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("CREATE TABLE glyphs(glyph_id, char); CREATE TABLE exemplars(instance_id, glyph_id);"
                                "INSERT INTO glyphs VALUES (1,'垂'); INSERT INTO exemplars VALUES ('i1',1); INSERT INTO glyphs VALUES (2,'𬺢');")

    def close(self):
        pass


def test_first_time_refused(monkeypatch):
    monkeypatch.setattr(_cv, "GlyphDB", FakeDB)
    monkeypatch.setattr(_cv, "glyph_db_path", lambda p=None: "x")
    e1 = NS(id="e1", payload={"shape": "垂"})
    e2 = NS(id="e2", payload={"shape": "𬺢"})     # 字头有、刻例 0 例＝第一次入库
    assert A._first_time([(e1, None), (e2, None)], None) == {"e2": "𬺢"}
