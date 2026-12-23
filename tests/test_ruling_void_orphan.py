"""撤裁定后『没人管』的格要拦住（GM4 12-23）：按册查卡、按册查别的有效裁定，u 每册自编、跨册会撞号。"""
import sqlite3

from guji_manager.datastore.ruling_void import orphan_cells


class Cur:
    """把 %s 换成 ? 的 sqlite 游标壳。"""

    def __init__(self, c):
        self.c = c

    def execute(self, q, a=()):
        self.cur = self.c.execute(q.replace("%s", "?"), a)

    def fetchall(self):
        return self.cur.fetchall()


def db():
    c = sqlite3.connect(":memory:")
    c.execute("create table pending_live(ws, vol, cell, state, u)")
    c.execute("create table text_decision(ws, book, id, kind, level, u)")
    return c


def row(key, u, id_):
    return {"key": key, "u": u, "id": id_}


def test_no_card_no_other_ruling_is_orphan():            # 全唐文 004 册：无卡、无别的裁定 → 孤格
    c = db()
    ws = "995ejelvk0"
    out = orphan_cells(Cur(c), ws, [row("004:172:9:22", 100, "evt_a")])
    assert [(o["book"], o["cell"], o["u"]) for o in out] == [("004", "172:9:22", 100)]


def test_open_card_in_same_book_ok_but_other_book_collision_is_not():   # 史記 38 册：同 u 的卡在别册不算
    c = db()
    ws = "988g3f0wsu"
    c.execute("insert into pending_live values(?,?,?,?,?)", (ws, "38", "51:2:17b", "open", 11136))
    assert orphan_cells(Cur(c), ws, [row("38:51:2:17b", 11136, "evt_r63~u")]) == []
    c.execute("delete from pending_live")
    c.execute("insert into pending_live values(?,?,?,?,?)", (ws, "39", "51:2:17b", "open", 11136))   # 别册撞号
    assert len(orphan_cells(Cur(c), ws, [row("38:51:2:17b", 11136, "evt_r63~u")])) == 1


def test_other_valid_ruling_keeps_cell_ok_and_closed_card_is_orphan():
    c = db()
    ws = "995ejelvk0"
    c.execute("insert into pending_live values(?,?,?,?,?)", (ws, "004", "1:1:1", "resolved", 5))
    c.execute("insert into text_decision values(?,?,?,?,?,?)", (ws, "004", "evt_other", "confirm", "human", 5))
    c.execute("insert into text_decision values(?,?,?,?,?,?)", (ws, "004", "evt_gone", "confirm", "ai", 5))
    assert orphan_cells(Cur(c), ws, [row("004:1:1:1", 5, "evt_gone")]) == []          # 另有人裁
    c.execute("delete from text_decision where id='evt_other'")
    assert len(orphan_cells(Cur(c), ws, [row("004:1:1:1", 5, "evt_gone")])) == 1      # 卡已结案、再无裁定
