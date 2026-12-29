"""字格身份账（字格永久编号 u，CV0 T1）：对照、账、init／advance、cell_ref。"""
import json
from pathlib import Path

import pytest

from guji_manager import uid
from guji_manager.cell_ref import UidMissing, cell_of, cell_ref, clear_cache
from guji_manager.uid import source
from guji_manager.uid.ledger import Ledger, make_line, verify
from guji_manager.uid.match import Cell, fresh, match_page

B = "vol31"


def col(page, colno, chars, x=1000, y0=100, h=50, w=40, sub=""):
    """一列竖排格：从上往下，每格高 h。"""
    return [Cell(f"{B}:{page}:{colno}:{i + 1}{sub}", (x, y0 + i * h, x + w, y0 + (i + 1) * h), c)
            for i, c in enumerate(chars)]


class Ctr:
    def __init__(self, n):
        self.n = n

    def __call__(self):
        self.n += 1
        return self.n


def test_fresh_reading_order():
    cells = col(1, 1, "天地玄黃")
    m = fresh(cells, Ctr(0))
    assert list(m.map.values()) == [1, 2, 3, 4]
    assert all(x.get("new") for x in m.lineage)


def test_same_cut_identity():
    old = col(1, 1, "天地玄黃")
    pu = {c.id: i + 1 for i, c in enumerate(old)}
    m = match_page(old, pu, old, Ctr(4))
    assert m.map == pu and m.lineage == [] and m.via["iou"] == 4


def test_insert_char_shifts_slots_keeps_u():
    """列里补一个字：后面整列格号都变，u 跟着框走。"""
    old = col(1, 1, "天玄黃")
    pu = {c.id: i + 1 for i, c in enumerate(old)}
    # 新切分：第 2 格是新补的「地」，原「玄」「黃」挪成第 3、4 格，框不变
    new = [Cell(f"{B}:1:1:1", old[0].box, "天"),
           Cell(f"{B}:1:1:2", (1000, 150, 1040, 175), "地"),
           Cell(f"{B}:1:1:3", old[1].box, "玄"),
           Cell(f"{B}:1:1:4", old[2].box, "黃")]
    # 让旧格框与新格错开：旧「玄」本在 150–200，新「地」只占 150–175，「玄」仍在 150–200 → 给新「玄」一点下移
    new[2] = Cell(f"{B}:1:1:3", (1000, 176, 1040, 226), "玄")
    new[3] = Cell(f"{B}:1:1:4", (1000, 226, 1040, 276), "黃")
    old = [old[0], Cell(old[1].id, (1000, 170, 1040, 222), "玄"), Cell(old[2].id, (1000, 224, 1040, 274), "黃")]
    m = match_page(old, pu, new, Ctr(3))
    assert m.map[f"{B}:1:1:1"] == 1
    assert m.map[f"{B}:1:1:3"] == 2 and m.map[f"{B}:1:1:4"] == 3
    assert m.map[f"{B}:1:1:2"] == 4 and {"u": 4, "new": True} in m.lineage


def test_delete_char_gone():
    old = col(1, 1, "天地玄")
    pu = {c.id: i + 1 for i, c in enumerate(old)}
    new = [old[0], old[2]]
    m = match_page(old, pu, new, Ctr(3))
    assert m.map == {old[0].id: 1, old[2].id: 3}
    assert {"u": 2, "gone": True} in m.lineage


def test_text_cell_not_matched_to_blank():
    """有字旧格不配给空格（史記 18 p2，11-26）：列首新切出空格、框与旧「唐」IoU 更大，u 仍跟字走；c=None（不知道字）照旧按框配。"""
    old = [Cell(f"{B}:2:5:1", (700, 330, 900, 470), "唐"), Cell(f"{B}:2:5:2", (700, 470, 900, 610), "國")]
    pu = {old[0].id: 33, old[1].id: 34}
    new = [Cell(f"{B}:2:5:1", (700, 323, 900, 440), ""),            # 空格：IoU 与旧「唐」最大
           Cell(f"{B}:2:5:2", (700, 409, 900, 570), "唐"),
           Cell(f"{B}:2:5:3", (700, 533, 900, 678), "國")]
    m = match_page(old, pu, new, Ctr(34))
    assert m.map == {new[0].id: 35, new[1].id: 33, new[2].id: 34}
    unknown = [Cell(new[0].id, new[0].box, None), new[1], new[2]]
    m2 = match_page(old, pu, unknown, Ctr(34))
    assert m2.map[new[0].id] == 33                                   # 不知道字：照旧按框（有墨的待审格不受影响）


def test_split_half_cells_first_read_keeps_u():
    """一格拆成夹注两半 a/b：先读的 a 沿用原 u，b 发新号记 split_from。"""
    old = [Cell(f"{B}:2:3:5", (1000, 100, 1040, 150), "注")]
    new = [Cell(f"{B}:2:3:5a", (1020, 100, 1040, 150), "小"),
           Cell(f"{B}:2:3:5b", (1000, 100, 1020, 150), "注")]
    m = match_page(old, {old[0].id: 7}, new, Ctr(9))
    assert m.map == {f"{B}:2:3:5a": 7, f"{B}:2:3:5b": 10}
    assert m.lineage == [{"u": 10, "split_from": 7}]
    assert m.via["split"] == 2


def test_merge_keeps_smaller_u():
    old = [Cell(f"{B}:2:3:5a", (1020, 100, 1040, 150), "注"),
           Cell(f"{B}:2:3:5b", (1000, 100, 1020, 150), "注")]
    new = [Cell(f"{B}:2:3:5", (1000, 100, 1040, 150), "注")]
    m = match_page(old, {old[0].id: 12, old[1].id: 8}, new, Ctr(20))
    assert m.map == {f"{B}:2:3:5": 8}
    assert m.lineage == [{"u": 12, "into": 8}] and not m.merge_conflicts


def test_merge_blank_blank_still_into():
    old = [Cell(f"{B}:2:3:5a", (1020, 100, 1040, 150), "□"), Cell(f"{B}:2:3:5b", (1000, 100, 1020, 150), "□")]
    new = [Cell(f"{B}:2:3:5", (1000, 100, 1040, 150), "□")]
    m = match_page(old, {old[0].id: 12, old[1].id: 8}, new, Ctr(20))
    assert m.lineage == [{"u": 12, "into": 8}] and not m.merge_conflicts


def test_merge_different_char_is_gone_and_reported():
    """旧格有字、并进去的新格字不同：不记 into，记 gone，报出来（换包丢字，汉书 29 欽定四庫全書）。"""
    old = [Cell(f"{B}:2:3:5a", (1020, 100, 1040, 150), "定"),
           Cell(f"{B}:2:3:5b", (1000, 100, 1020, 150), "欽")]
    new = [Cell(f"{B}:2:3:5", (1000, 100, 1040, 150), "欽")]
    m = match_page(old, {old[0].id: 12, old[1].id: 8}, new, Ctr(20))
    assert m.map == {f"{B}:2:3:5": 8}
    assert m.lineage == [{"u": 12, "gone": True}]
    assert m.merge_conflicts == [{"old": old[0].id, "char": "定", "into": f"{B}:2:3:5", "new_char": "欽", "u": 12}]


def test_merge_ruling_on_blank_book_text_counts_as_char():
    """书文 □ 但裁定有字（汉书 15 26:1:12：旧 11a「土」、11b「加」）：并成大字格，新字与某旧格裁定不同的那格不并。"""
    old = [Cell(f"{B}:26:1:11a", (1020, 100, 1040, 150), "□", "土"),
           Cell(f"{B}:26:1:11b", (1000, 100, 1020, 150), "□", "加")]
    new = [Cell(f"{B}:26:1:12", (1000, 100, 1040, 150), "土")]
    m = match_page(old, {old[0].id: 5267, old[1].id: 5278}, new, Ctr(20))
    assert m.map == {f"{B}:26:1:12": 5267}
    assert [x["u"] for x in m.merge_conflicts] == [5278] and m.merge_conflicts[0]["char"] == "加"


def test_merge_unknown_new_char_not_judged():
    old = [Cell(f"{B}:2:3:5a", (1020, 100, 1040, 150), "定"), Cell(f"{B}:2:3:5b", (1000, 100, 1020, 150), "欽")]
    new = [Cell(f"{B}:2:3:5", (1000, 100, 1040, 150), None)]
    m = match_page(old, {old[0].id: 12, old[1].id: 8}, new, Ctr(20))
    assert m.lineage == [{"u": 12, "into": 8}]


def test_text_fallback_without_boxes():
    old = [Cell(f"{B}:1:1:{i}", None, c) for i, c in enumerate("天地玄黃", 1)]
    pu = {c.id: i + 10 for i, c in enumerate(old)}
    new = [Cell(f"{B}:1:1:{i}", None, c) for i, c in enumerate("天玄黃", 1)]
    m = match_page(old, pu, new, Ctr(20))
    assert m.map == {f"{B}:1:1:1": 10, f"{B}:1:1:2": 12, f"{B}:1:1:3": 13}
    assert {"u": 11, "gone": True} in m.lineage and m.via["text"] == 3


def test_placeholder_not_text_matched():
    old = [Cell(f"{B}:1:1:1", None, "□")]
    new = [Cell(f"{B}:1:1:1", None, "□")]
    m = match_page(old, {old[0].id: 1}, new, Ctr(1))
    assert m.map == {new[0].id: 2}


# ───────────────────────── 账 ─────────────────────────

@pytest.fixture
def fb(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    monkeypatch.setattr("guji_manager.uid.ledger.default_root", lambda: tmp_path / "feedback" / "uid")
    clear_cache()
    yield tmp_path / "feedback" / "uid"
    clear_cache()


def _char_cord(pages):
    char = {"pages": []}
    cord = {"pages": []}
    for pg, cells in pages.items():
        char["pages"].append({"page": pg, "columns": [{"cells": [
            {"a": c.id.split(":", 1)[1], "c": c.c} for c in cells]}]})
        cord["pages"].append({"page": pg, "cells": [
            {"a": c.id.split(":", 1)[1], "box": [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]]}
            for c in cells]})
    return char, cord


def test_init_from_book_text_reading_order(fb):
    char, cord = _char_cord({1: col(1, 1, "天地"), 2: col(2, 1, "玄黃宇")})
    r = uid.init_from_book_text(B, char, cord)
    assert r["cells"] == 5 and r["u_max"] == 5
    led = Ledger.load(B)
    assert led.u_map() == {"1:1:1": 1, "1:1:2": 2, "2:1:1": 3, "2:1:2": 4, "2:1:3": 5}
    assert verify(led) == []
    with pytest.raises(SystemExit):
        uid.init_from_book_text(B, char, cord)       # 已有账不覆盖


def test_init_copies_u_and_retired(fb):
    char, cord = _char_cord({1: col(1, 1, "天地")})
    char["pages"][0]["columns"][0]["cells"][0]["u"] = 5
    char["pages"][0]["columns"][0]["cells"][1]["u"] = 9
    char["u_max"] = 11
    char["u_retired"] = [{"u": 6, "into": 5}, {"u": 11, "gone": True}]
    uid.init_from_book_text(B, char, cord)
    led = Ledger.load(B)
    assert led.u_map() == {"1:1:1": 5, "1:1:2": 9}
    assert led.u_max() == 11 and set(led.retired()) == {6, 11}
    assert verify(led) == []


class FakeStore:
    pass


def test_advance_and_cell_ref(fb, monkeypatch):
    # 旧切分漏切：「玄」格其实压着「地玄」两字
    old = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 250), "玄"),
           Cell(f"{B}:1:1:3", (1000, 250, 1040, 300), "黃")]
    char, cord = _char_cord({1: old})
    uid.init_from_book_text(B, char, cord)
    assert cell_ref(f"{B}:1:1:2") == 2
    # 重切：补出「地」，后面格号顺移
    newcut = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"),
              Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
              Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄"),
              Cell(f"{B}:1:1:4", (1000, 250, 1040, 300), "黃")]
    boxes = {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in newcut}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "shaA+p1")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, "shaA+p1", newcut, boxes))
    r = uid.advance(B, FakeStore(), booktext=None)
    assert r["entered"] == 1 and r["u_max"] == 4
    assert cell_ref(f"{B}:1:1:3") == 2 and cell_ref(f"{B}:1:1:4") == 3 and cell_ref(f"{B}:1:1:2") == 4
    assert cell_of(2, B) == f"{B}:1:1:3"
    # 同一份切分再跑：不动
    assert uid.advance(B, FakeStore(), booktext=None)["entered"] == 0
    led = Ledger.load(B)
    assert len(led.lines) == 2 and led.by_sha(1, "shaA+p1") is not None
    prev, cur = led.page_pair(1)
    assert prev["src"] == "init" and cur["cells_sha"] == "shaA+p1"
    assert cur["lineage"] == [{"u": 4, "split_from": 2}]
    assert verify(led) == []
    with pytest.raises(UidMissing):
        cell_ref(f"{B}:1:1:9")


def test_cell_ref_identity_without_ledger(fb):
    assert cell_ref("vol99:1:1:1") == "vol99:1:1:1"
    assert cell_of("vol99:1:1:1a") == "vol99:1:1:1a"


def test_verify_catches_lost_u(fb):
    led = Ledger.load(B)
    led.append([make_line(B, 1, "s1", {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2}),
                make_line(B, 1, "s2", {f"{B}:1:1:1": 1})])            # u=2 没记 gone
    errs = verify(Ledger.load(B))
    assert any("没有去处" in e for e in errs)


def test_ledger_line_is_central_db_event(fb):
    """账文件归中心库 uid_ledger 表（12-14 起；原在 events）：每行有 id，target 不带 page（不被页表 rev 闸拦）。"""
    from guji_manager.datastore.scope import classify
    assert classify("feedback/uid/vol31.jsonl") == "uid_ledger"
    d = make_line(B, 3, "s", {f"{B}:3:1:1": 1})
    assert d["id"].startswith("uid-vol31-p0003-") and d["target"] == {"book": B}
    json.dumps(d, ensure_ascii=False)


def test_chars_fresh_only_when_seed_admit_on_current_cut():
    from types import SimpleNamespace as NS
    from guji_manager.uid import source

    class Store:
        def __init__(self, up, cur):
            self.up, self.cur = up, cur

        def manifest(self, book, step):
            return NS(get=lambda k: NS(upstream={"char_index": self.up}) if self.up else None)

        def sha(self, book, step, key):
            return self.cur

    assert source.chars_fresh(Store("abc", "abc"), "vol28", "p0003")
    assert not source.chars_fresh(Store("abc", "def"), "vol28", "p0003")   # 重切后没重跑识字
    assert not source.chars_fresh(Store(None, "def"), "vol28", "p0003")    # 没有 seed_admit


def test_on_promote_pulls_advances_pushes(fb, monkeypatch):
    """标 main 后：有账的册先拉账、取包入账、有新行才推；没账的册不碰。"""
    from guji_manager.uid import promote
    monkeypatch.setenv("GUJI_WORKSPACE", str(fb))      # on_promote 会改它：用 monkeypatch 兜住，测完还原
    calls = []
    monkeypatch.setattr(promote, "_db", lambda op, book, ws, env: (calls.append(op), (True, ""))[1])
    monkeypatch.setattr("guji_manager.datastore.packs.fetch_products", lambda book, dest, label=None: calls.append(("fetch", label)))
    import guji_manager.uid as U
    monkeypatch.setattr(U, "enabled", lambda book, root=None: book == "volA")
    monkeypatch.setattr(U, "advance", lambda book, store, **k: {"entered": 2, "u_max": 9, "via": {}})
    promote.on_promote("volB", "L1", str(fb))
    assert calls == []
    promote.on_promote("volA", "L1", str(fb))
    assert calls == ["pull", ("fetch", "L1"), "push"]
    calls.clear()
    monkeypatch.setattr(U, "advance", lambda book, store, **k: {"entered": 0, "u_max": 9, "via": {}})
    promote.on_promote("volA", "L1", str(fb))
    assert calls == ["pull", ("fetch", "L1"), "push"]          # 切分没变：记一笔「已对过」并推
    calls.clear()
    promote.on_promote("volA", "L1", str(fb))
    assert calls == ["pull", ("fetch", "L1"), "push"]          # 同一包重标 main：再记一笔带时间的「已对过」（自检不报缺）


def test_on_promote_first_entry_when_book_enabled(fb, monkeypatch):
    """书已启用 u（账目录里有别册的账）而本册没账（没 book-text 的册）：标 main 时按 main 包首次入账；整书没账不碰。"""
    from guji_manager.uid import promote
    monkeypatch.setenv("GUJI_WORKSPACE", str(fb))
    calls = []
    monkeypatch.setattr(promote, "_db", lambda op, book, ws, env: (calls.append(op), (True, ""))[1])
    monkeypatch.setattr("guji_manager.datastore.packs.fetch_products", lambda book, dest, label=None: calls.append(("fetch", label)))
    import guji_manager.uid as U
    def adv(book, store, **k):
        assert k.get("src") == "promote"                     # 钩子写的行 src＝promote
        return {"entered": 3, "u_max": 30, "via": {"new": 30}}
    monkeypatch.setattr(U, "advance", adv)
    assert not U.book_enabled()
    promote.on_promote("volB", "L1", str(fb))
    assert calls == []
    uid.init_from_book_text(B, *_char_cord({1: [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天")]}))
    assert U.book_enabled() and not U.enabled("volB")
    promote.on_promote("volB", "L1", str(fb))
    assert calls == ["pull", ("fetch", "L1"), "push"]


def test_advance_first_entry_without_ledger(fb, monkeypatch):
    """没账的册直接 advance＝首次入账：读序 1..N 发号。"""
    cut = [Cell("volQ:1:1:1", (1000, 100, 1040, 150), "天"), Cell("volQ:1:1:2", (1000, 200, 1040, 250), "地")]
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "shaQ")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "shaQ", cut, {}))
    monkeypatch.setenv("GUJI_ACTOR", "T-actor")
    r = uid.advance("volQ", FakeStore(), booktext=None, src="promote")
    assert r["entered"] == 1 and r["u_max"] == 2
    d = uid.Ledger.load("volQ").page(1)
    assert d["src"] == "promote" and d["by"] == "T-actor"
    assert uid.Ledger.load("volQ").page(1)["map"] == {"volQ:1:1:1": 1, "volQ:1:1:2": 2}


def _bt_scenario(fb, monkeypatch):
    """旧账：天 玄 黃（1..3）；book-text 改字工具补了「地」发 u=7（u_max=7），框在「天」「玄」之间。cv 重切也切出「地」。"""
    from guji_manager.uid import booktext as BT
    old = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 200, 1040, 250), "玄"),
           Cell(f"{B}:1:1:3", (1000, 250, 1040, 300), "黃")]
    char, cord = _char_cord({1: old})
    uid.init_from_book_text(B, char, cord)
    newcut = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"),
              Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
              Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄"),
              Cell(f"{B}:1:1:4", (1000, 250, 1040, 300), "黃")]
    boxes = {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in newcut}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "shaB+p1")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, "shaB+p1", newcut, boxes))
    bchar, bcord = _char_cord({1: [old[0], Cell(f"{B}:1:1:1x", (1002, 152, 1040, 198), "地"), old[1], old[2]]})
    for x, u in zip(bchar["pages"][0]["columns"][0]["cells"], (1, 7, 2, 3)):
        x["u"] = u
    bchar["u_max"] = 7
    return BT.from_char(bchar, bcord, "fake")


def test_advance_adopts_book_text_u(fb, monkeypatch):
    bt = _bt_scenario(fb, monkeypatch)
    r = uid.advance(B, FakeStore(), booktext=bt)
    assert r["book_text_adopted"] == 1
    led = Ledger.load(B)
    cur = led.page(1)
    assert cur["map"][f"{B}:1:1:2"] == 7 and cur["map"][f"{B}:1:1:3"] == 2
    assert {"u": 7, "new": True, "src": "book-text"} in cur["lineage"]
    assert cur["id"] == uid.ledger.line_id(B, 1, "shaB+p1", cur["map"])
    assert verify(led) == []


def test_advance_new_u_above_book_text_floor(fb, monkeypatch):
    bt = _bt_scenario(fb, monkeypatch)
    bt.cells[1] = [(u, b, c) for u, b, c in bt.cells[1] if u != 7]   # book-text 那格对不上，但号 7 已用过
    bt.retired = {9}
    r = uid.advance(B, FakeStore(), booktext=bt)
    assert r["book_text_adopted"] == 0
    assert Ledger.load(B).page(1)["map"][f"{B}:1:1:2"] == 10      # 不发 4..9（book-text u_max 7、作废号 9）


def test_booktext_chapter_names_and_required(fb, tmp_path, monkeypatch):
    """史記册配置没写 chapter_width：册配置给 01，book-text 是 001.char.json——两位三位都找；
    账是从 book-text 建的册找不到 book-text 时 advance 报错，不静默只看账。"""
    from guji_manager.uid import booktext as BT
    assert BT.chapter_names("01") == ["01", "001", "1"]
    assert BT.chapter_names("001") == ["001", "01", "1"]
    char, cord = _char_cord({1: [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天")]})
    char["u_max"] = 9
    d = tmp_path / "bt" / "Book" / "x" / "y" / "z" / "abcxyz" / "default"
    d.mkdir(parents=True)
    import json as _j
    (d / "001.char.json").write_text(_j.dumps(char), encoding="utf-8")
    monkeypatch.setattr("guji_manager.online_lists.ident", lambda book, ws=None: ("abcxyz", "01"))
    monkeypatch.setattr("guji_manager.online_lists.book_text_dir", lambda repo, bid: str(tmp_path / "bt" / "Book/x/y/z" / bid))
    bt = BT.load(B, repo=str(tmp_path / "bt"))
    assert bt is not None and bt.u_max == 9 and bt.path.endswith("001.char.json")
    uid.init_from_book_text(B, char, cord)
    assert BT.required(uid.Ledger.load(B))
    monkeypatch.setattr(BT, "load", lambda *a, **k: None)
    import pytest
    with pytest.raises(SystemExit, match="book-text"):
        uid.advance(B, FakeStore())
    uid.advance(B, FakeStore(), booktext=None, pages=[])       # 明说不参考（--no-book-text）照旧能跑


def test_page_cells_sha_falls_back_on_old_cv(monkeypatch):
    """旧 cv 没有 feedback.rulings.page_cells_sha：按 bindings.page_state 同口径自算。"""
    import guji_manager._cv as C
    from guji_manager.uid import source as S
    real = C.__getattr__

    ps = {"v": ("aaa", "bbb")}

    def no_pcs(name):
        if name == "page_cells_sha":
            raise AttributeError(name)
        if name == "page_state":
            return lambda book, page, store: ps["v"]
        return real(name)
    monkeypatch.setattr(C, "__getattr__", no_pcs)
    assert S.page_cells_sha(B, 1, None) == "aaa+bbb"
    ps["v"] = ("aaa", None)
    assert S.page_cells_sha(B, 1, None) == "aaa+"
    ps["v"] = (None, "b")
    assert S.page_cells_sha(B, 1, None) is None


def test_booktext_remote_when_no_local_repo(fb, tmp_path, monkeypatch):
    """本机没有 book-text 仓：从 raw（这里用 file://）只取这一章，章号两位三位都试；取不到网时用缓存。"""
    from guji_manager.uid import booktext as BT
    char, cord = _char_cord({1: [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天")]})
    char["u_max"] = 11
    import json as _j
    src = tmp_path / "raw"
    d = src / "Book" / "x" / "y" / "z" / "abcxyz" / "default"
    d.mkdir(parents=True)
    (d / "001.char.json").write_text(_j.dumps(char), encoding="utf-8")
    (d / "001.cord.json").write_text(_j.dumps(cord), encoding="utf-8")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path / "no-such-repo"))
    monkeypatch.setenv("GUJI_BOOK_TEXT_RAW", src.as_uri())
    monkeypatch.setenv("GUJI_BOOK_TEXT_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr("guji_manager.online_lists.ident", lambda book, ws=None: ("abcxyz", "01"))
    monkeypatch.setattr("guji_manager.online_lists.book_text_dir", lambda repo, bid: f"{repo}/Book/x/y/z/{bid}")
    bt = BT.load(B)
    assert bt is not None and bt.u_max == 11 and bt.path.endswith("001.char.json") and 1 in bt.cells
    assert (tmp_path / "cache" / "Book/x/y/z/abcxyz/default/001.char.json").exists()
    (d / "001.char.json").unlink()                       # 「断网」：raw 取不到，用缓存
    monkeypatch.setenv("GUJI_BOOK_TEXT_RAW", (tmp_path / "gone").as_uri())
    assert BT.load(B).u_max == 11


def test_sync_marks_unchanged_pack_and_labels_lines(fb, monkeypatch):
    """sync：入了页就给行记 label；包的切分没变（入 0 页）就写一笔 page 0「已对过」记号，只写一次；有改动才推。"""
    from guji_manager.uid import promote
    monkeypatch.setenv("GUJI_WORKSPACE", str(fb))
    calls = []
    monkeypatch.setattr("guji_manager.datastore.packs.main_label", lambda book, *a, **k: "L1")   # 12-22 起推库的 sync 要核标签＝现行 main 包
    monkeypatch.setattr(promote, "_db", lambda op, book, ws, env: (calls.append(op), (True, ""))[1])
    uid.init_from_book_text(B, *_char_cord({1: [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天")]}))
    import guji_manager.uid as U
    monkeypatch.setattr(U, "advance", lambda book, store, **k: {"entered": 0, "u_max": 1, "via": {}})
    r = promote.sync(B, "L1", str(fb), products="local")
    assert r["status"] == "synced" and calls == ["pull", "push"]
    d = uid.Ledger.load(B).lines[-1]
    assert d["page"] == 0 and d["label"] == "L1" and d["map"] == {} and d["src"] == "sync"
    assert uid.verify(uid.Ledger.load(B)) == []
    calls.clear()
    assert promote.sync(B, "L1", str(fb), products="local")["status"] == "unchanged" and calls == ["pull"]
    # 同一个包撤回又重标 main（标 main 钩子／uidsync 单 reconfirm）：再记一笔带时间的，自检按时间比才不一直报缺
    calls.clear()
    r = promote.sync(B, "L1", str(fb), products="local", reconfirm=True)
    assert r["status"] == "synced" and calls == ["pull", "push"]
    d2 = uid.Ledger.load(B).lines[-1]
    # id＝uid-<册>-sync-<label 哈希>-<时间到秒>-<写者尾巴>[-<序号>]：同一秒才会多出序号，跨秒时间戳不同，所以只比到 label 哈希为止
    base = d["id"].rsplit("-", 2)[0]
    assert d2["id"].startswith(base + "-") and d2["id"] != d["id"] and d2["label"] == "L1" and d2["ts"] >= d["ts"]
    assert uid.verify(uid.Ledger.load(B)) == []
    assert promote.sync("volZ", "L1", None, products="local")["status"] in ("synced", "disabled")


def test_audit_missing_by_pointer_time(monkeypatch):
    """自检：账最晚一行早于 main 指针时间才算缺；没账的册不管。"""
    from guji_manager.uid import audit as A
    monkeypatch.setattr(A, "mains", lambda src, ws: {"01": ("L2", "20261125T102628Z"), "02": ("L3", "20261125T090000Z"),
                                                    "03": ("L4", "20261125T090000Z")})
    monkeypatch.setattr(A, "ledger_state", lambda conn, ws: {"01": "2026-11-25T10:00:00Z", "02": "2026-11-25T09:30:00Z"})
    got = A.missing(None, None, "988g3f0wsu")
    assert [(m["book"], m["label"]) for m in got] == [("01", "L2")]
    assert A.book_id_of("siku-zongmu") == "96mid1ogzk" and A.book_id_of("988g3f0wsu") == "988g3f0wsu"
    assert A._ver("0.6.8") < A.MIN_MANAGER <= A._ver("0.6.16")


def test_audit_cv_for_uses_pack_cv_tag():
    from guji_manager.uid.audit import cv_for
    seen = []

    def ok(ref):
        seen.append(ref)
        return "a" * 40

    def missing(ref):
        raise ValueError(ref)

    assert cv_for("cv0.7.104-c76-g-640c04-k11-qtw054-vj1", resolve=ok) == "v0.7.104" and seen == ["v0.7.104"]
    assert cv_for("cv0.7.104-c76", resolve=missing) == "main"          # tag 不在：退回缺省
    assert cv_for("r15frame-a2", fallback="dev", resolve=ok) == "dev"   # 标签不带版本
    assert cv_for("cv0.7.104-c76", pinned="0.7.99", resolve=ok) == "v0.7.99"         # 册 yaml 钉的优先
    assert cv_for("cv0.7.104-c76", pinned="v9.9.9", resolve=lambda r: missing(r) if r == "v9.9.9" else ok(r)) == "v0.7.104"


def test_lacks_u_and_stamp_lines(fb):
    """推库闸：册有账却没带 u 的人裁／裁定判出来；uid stamp 只补锚在同一份切分上的（史記「歲暫歸一」批，11-26）。"""
    import json as _j
    from guji_manager.u_stamp import lacks_u
    from guji_manager.uid.cli import stamp_lines
    lg = Ledger.load(B)
    lg.append([make_line(B, 3, "aaa+bbb", {f"{B}:3:1:1": 7, f"{B}:3:1:2": 8})])
    has = lambda b: b == B
    t = {"unit": "cell", "key": f"{B}:3:1:2", "anchor": {"cells_sha": {"row_segment": "aaa"}}}
    assert lacks_u("confirm", t, {}, has) == f"{B}:3:1:2"
    assert lacks_u("confirm", {**t, "anchor": {"u": 8}}, {}, has) is None
    assert lacks_u("confirm", {**t, "key": "vol02:3:1:2"}, {}, has) is None          # 没账的册不管
    assert lacks_u("ctx_ruling", {}, {"cell": f"{B}:3:1:1"}, has) == f"{B}:3:1:1"
    assert lacks_u("uid_ledger", {"book": B}, {}, has) is None
    ok = {"id": "e1", "kind": "confirm", "target": t, "payload": {}}
    old = {"id": "e2", "kind": "confirm", "target": {**t, "anchor": {"cells_sha": {"row_segment": "zzz"}}}, "payload": {}}
    lines = [_j.dumps(ok), _j.dumps(old), ""]
    new, done, left = stamp_lines(lines, lambda b: Ledger.load(b))
    assert [d["u"] for d in done] == [8] and [x["id"] for x in left] == ["e2"]
    assert _j.loads(new[0])["target"]["anchor"]["u"] == 8 and new[1] == lines[1] and new[2] == ""


def test_retire_into_maps_old_cell(tmp_path):
    """11-26 ZM：重切后旧 u 记了 gone、新格另发号；看图确认是同一格 → retire-into 并账，
    对照表（账内、book-text 两种）把旧格当改号接到新格，标点／专名／人裁跟过去。"""
    from guji_manager.swap.booktext import cell_table_by_u
    from guji_manager.u_table import table_rows
    from guji_manager.uid.cli import retire_into_line
    from guji_manager.uid.ledger import Ledger, make_line, verify
    B = "vol16"
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 164, "S1", {f"{B}:164:3:1": 1, f"{B}:164:3:2": 2}, chars={f"{B}:164:3:1": "三"}),
                make_line(B, 164, "S2", {f"{B}:164:3:1": 3, f"{B}:164:3:2": 2}, chars={f"{B}:164:3:1": "一"},
                          lineage=[{"u": 1, "gone": True}, {"u": 3, "new": True}])])
    d, probs = retire_into_line(led, [(1, 3), (2, 3), (3, 9)])
    assert len(probs) == 2 and d["page"] == 0 and d["lineage"] == [{"u": 1, "into": 3, "was": "gone"}]
    led.append([d])
    led = Ledger.load(B, tmp_path)
    assert led.retired()[1] == {"u": 1, "into": 3} and verify(led) == []
    assert led.page_pair(164)[0]["cells_sha"] == "S1"             # 页的上一份／当前一份不受影响
    rows = {r["旧格"] or r["新格"]: r for r in table_rows(led)}
    assert rows[f"{B}:164:3:1"]["类别"] == "同格" and "并入 u3" in rows[f"{B}:164:3:1"]["说明"]
    assert not any(r["类别"] == "新增" for r in table_rows(led))
    def ch(cells):
        return {"pages": [{"columns": [{"cells": cells}]}]}
    old = ch([{"a": "164:3:1", "c": "三", "u": 1}, {"a": "164:3:2", "c": "經", "u": 2}])
    new = {**ch([{"a": "164:3:1", "c": "一", "u": 3}, {"a": "164:3:2", "c": "經", "u": 2}]),
           "u_retired": [{"u": 1, "into": 3}]}
    # 12-22 起：并进去的旧格有真字、新格是别的字（三→一）不再当同格悄悄改字，旧格删并带 merge_conflict，新格新增
    t = cell_table_by_u(old, new)
    r = [x for x in t if x["old"] == "164:3:1"][0]
    assert r["kind"] == "删" and r["merge_conflict"] and [x for x in t if x["kind"] == "新增"]
    # 字相同（或 same 判同字）照旧并成同格
    new2 = {**ch([{"a": "164:3:1", "c": "叁", "u": 3}, {"a": "164:3:2", "c": "經", "u": 2}]), "u_retired": [{"u": 1, "into": 3}]}
    assert [x for x in cell_table_by_u(old, new2, lambda a, b: {a, b} == {"三", "叁"}) if x["old"] == "164:3:1"][0]["kind"] == "同格"
    assert retire_into_line(led, [(1, 3)])[0] is None             # 重记不重复


def test_revive_gone_u(tmp_path):
    """11-26 vol20 229:1:1：新切漏了页首「一」，旧 u 记了 gone；book-text 补回该格沿用旧 u → uid revive 让账上也复活。"""
    from guji_manager.uid.cli import revive_line
    from guji_manager.uid.ledger import Ledger, make_line, verify
    B = "vol20"
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 229, "S1", {f"{B}:229:1:1": 7, f"{B}:229:1:2": 8}),
                make_line(B, 229, "S2", {f"{B}:229:1:2": 8}, boxes={f"{B}:229:1:2": [1, 2, 3, 4]},
                          lineage=[{"u": 7, "gone": True}])])
    assert led.retired() == {7: {"u": 7, "gone": True}}
    assert revive_line(led, 8, "229:1:1")[0] is None                 # 现行的 u 不收
    assert revive_line(led, 99, "229:1:1")[0] is None                # 没发过的不收
    assert revive_line(led, 7, "229:1:2")[0] is None                 # 格已有 u 不收
    d, probs = revive_line(led, 7, "229:1:1", box=[1581, 91, 105, 19], char="一", why="看图")
    assert probs == [] and d["cells_sha"] == "S2" and d["page"] == 229
    assert list(d["map"]) == [f"{B}:229:1:1", f"{B}:229:1:2"] and d["boxes"][f"{B}:229:1:1"] == [1581, 91, 105, 19]
    led.append([d])
    led = Ledger.load(B, tmp_path)
    assert led.retired() == {} and led.cell_of(7) == f"{B}:229:1:1" and verify(led) == []
    assert led.by_sha(229, "S2")["id"] == d["id"]                    # cv 按 cells_sha 找行取到复活后的
    assert revive_line(led, 7, "229:1:1")[0] is None                 # 重记不重复


def test_back_to_earlier_cut_gets_unique_id(tmp_path):
    """QTW 11-26：重切让页回到账上更早的某份切分（cells_sha、map 都同）→ 新行 id 与旧行同，推库主键重。
    append 加 -r<n>；旧版本已写出的重复 id 用 fix_dup_ids 改名。"""
    import json as _j
    from guji_manager.uid.ledger import Ledger, fix_dup_ids, make_line, verify
    B = "031"
    led = Ledger.load(B, tmp_path)
    a = make_line(B, 3, "S1", {f"{B}:3:1:1": 1})
    b = make_line(B, 3, "S2", {f"{B}:3:1:1": 1})
    c = make_line(B, 3, "S1", {f"{B}:3:1:1": 1})
    assert a["id"] == c["id"]
    led.append([a, b])
    led.append([c])
    led = Ledger.load(B, tmp_path)
    ids = [d["id"] for d in led.lines]
    assert len(set(ids)) == 3 and ids[2] == ids[0] + "-r2" and led.page(3)["cells_sha"] == "S1" and verify(led) == []
    # 老版本写出的重复：直接写文件
    p = led.path
    p.write_text(p.read_text() + _j.dumps(make_line(B, 3, "S2", {f"{B}:3:1:1": 1})) + "\n" + '{"kind":"other","id":"x"}\n')
    fixed = fix_dup_ids(B, tmp_path)
    assert [f[2] for f in fixed] == [ids[1] + "-r2"]
    led = Ledger.load(B, tmp_path)
    assert len({d["id"] for d in led.lines}) == 4 and p.read_text().rstrip().endswith('{"kind":"other","id":"x"}')
    assert fix_dup_ids(B, tmp_path) == []


# ── 12-02 脉经第 2 册 p17：拆格后同一份切分入账两次（pipeline 末尾钩子、9 秒后推包），旧 7a/7b/8a/8b 被记 gone ──

def _mj_p17():
    from pathlib import Path
    return json.loads((Path(__file__).parent / "data" / "uid_mj2_p17_col1.json").read_text(encoding="utf-8"))


def _mj_line(d, src="advance"):
    us = set(d["map"].values())
    lin = [x for x in d["lineage"] if x["u"] in us or x.get("gone") or "into" in x]
    return make_line("2", 17, d["cells_sha"], d["map"], boxes=d["boxes"], chars=d["chars"] or None, lineage=lin, src=src)


def test_mj_p17_stale_shrink_page_not_entered(tmp_path, monkeypatch):
    """第一次入账时 cell_shrink 还是旧切分的（字框按格号取，新 9a 拿到旧 9a 的框）：这页先不入账，不发号、不记 gone。"""
    from types import SimpleNamespace as NS
    D = _mj_p17()
    led = Ledger.load("2", tmp_path)
    led.append([_mj_line(D["base"])])

    class Store:
        def manifest(self, book, step):
            return NS(get=lambda k: NS(upstream={"cells": "OLD"}))

        def sha(self, book, step, key):
            return "NEW"
    assert not source.shrink_fresh(Store(), "2", "p0017", "row_segment")
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: D["bad"]["cells_sha"])
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, D["bad"]["cells_sha"], [], {}, stale="x"))
    r = uid.advance("2", Store(), [17], root=tmp_path, booktext=None)
    assert r["entered"] == 0 and r["stale_shrink"] == [17] and len(Ledger.load("2", tmp_path).lines) == 1


def test_mj_p17_same_cut_reentry_matches_previous_distinct_cut(tmp_path):
    """账上已有入错的一行（同一份切分、旧字块）：推包再入时以上一份**不同的**切分为底，旧 7a/7b/8a/8b 的 u 配回新 9a/9b/10a/10b
    （记 revived），前次发的号能沿用就沿用，不再发新号；谱系相对现行行自洽。"""
    from guji_manager.uid import _Counter, enter_page
    D = _mj_p17()
    led = Ledger.load("2", tmp_path)
    led.append([_mj_line(D["base"]), _mj_line(D["bad"])])
    cells = [Cell(k, (b[0], b[1], b[0] + b[2], b[1] + b[3])) for k, b in D["fresh"]["boxes"].items()]
    nxt = _Counter(led.u_max())
    top = nxt.n
    d = enter_page(led, source.PageCut(17, D["fresh"]["cells_sha"], cells, D["fresh"]["boxes"]), nxt)
    m = d["map"]
    assert [m[f"2:17:1:{k}"] for k in ("9a", "9b", "10a", "10b")] == [3386, 3400, 3387, 3401]
    assert m["2:17:1:11a"] == 3388 and m["2:17:1:11b"] == 3402
    assert m["2:17:1:7"] == 18845 and m["2:17:1:8"] == 18846          # 前次拆出发的号沿用
    assert {x["u"] for x in d["lineage"] if x.get("revived")} == {3386, 3387, 3400, 3401}
    assert nxt.n == top                                                # 不发新号
    led.append([d])
    assert verify(Ledger.load("2", tmp_path)) == []


# ── 12-02 修法 A：有备选切法列的页，主行之外登记「主切法」「候选全换」两份别名行（cv 定字步内按这两种状态查账）──

def test_alt_view_lines_register_base_and_cand(tmp_path, monkeypatch):
    from guji_manager import uid as U
    from guji_manager.uid.ledger import is_view
    B2 = "2"
    alt = [Cell(f"{B2}:5:1:1", (100, 100, 140, 150), "甲"), Cell(f"{B2}:5:2:1", (50, 100, 90, 160), "乙")]
    base = [Cell(f"{B2}:5:1:1", (100, 100, 140, 150)), Cell(f"{B2}:5:2:1", (52, 104, 88, 150)),
            Cell(f"{B2}:5:2:2", (50, 400, 90, 450))]                    # 主切法第 2 列多切出一格（备选里没有）
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B2, tmp_path)
    main = make_line(B2, 5, "S@alt2+P", {f"{B2}:5:1:1": 7, f"{B2}:5:2:1": 8}, boxes=bx(alt))
    led.append([main])
    monkeypatch.setattr(U, "_alt_states", lambda store, book, page, sha: [("alt_base", frozenset()), ("alt_cand", frozenset({2}))])

    def fake(store, book, page, with_chars=True):
        from open_guji_cv.products.alt_view import _overridden
        cols = _overridden(book, page)
        if cols:                                    # 候选全换＝定字后那份
            return source.PageCut(page, "S@alt2+P", alt, bx(alt))
        return source.PageCut(page, "S+P", base, bx(base))
    monkeypatch.setattr(source, "from_products", fake)
    vs = U.alt_view_lines(led, None, B2, 5, main)
    assert [v["view"] for v in vs] == ["alt_base"]                 # 候选状态 sha 与主行相同，不重登
    v = vs[0]
    assert v["cells_sha"] == "S+P" and v["for_sha"] == "S@alt2+P"
    assert v["map"] == {f"{B2}:5:1:1": 7, f"{B2}:5:2:1": 8}       # 同格复用 u，多出来的格不发号
    assert v["via"] == {"view": 2, "no_u": 1}
    led.append(vs)
    led = Ledger.load(B2, tmp_path)
    assert is_view(led.lines[-1]) and led.page(5)["id"] == main["id"]   # 现行行仍是主行
    assert led.by_sha(5, "S+P")["map"][f"{B2}:5:2:1"] == 8              # cv 按主切法 sha 查得到
    assert verify(led) == [] and led.u_max() == 8
    assert U.alt_view_lines(led, None, B2, 5, main) == []               # 再跑不重登
    main2 = dict(main, map={f"{B2}:5:1:1": 7, f"{B2}:5:2:1": 9})       # 主行同 sha 重入账换了号（12-04 脉经 1:12）
    again = U.alt_view_lines(led, None, B2, 5, main2)
    assert [v2["map"] for v2 in again] == [{f"{B2}:5:1:1": 7, f"{B2}:5:2:1": 9}]   # 旧别名行有 8、主行已没有：重登
    bad = dict(v, id="x", map={f"{B2}:5:1:1": 99})
    led.lines.append(bad)
    assert any("主行没有的 u" in e for e in verify(led))


def test_mark_synced_ids_never_collide_across_writers(tmp_path, monkeypatch):
    """12-13 後汉书：两台机器各写一笔同 label 的标记，id 不能相同（否则推库撞同键异内容）。"""
    from guji_manager import uid
    monkeypatch.setenv("GUJI_ACTOR", "m1")
    assert uid.mark_synced("27", "lab", root=tmp_path)
    assert not uid.mark_synced("27", "lab", root=tmp_path)            # 同 label 已有 → 不写
    other = tmp_path / "o"
    other.mkdir()
    monkeypatch.setenv("GUJI_ACTOR", "m2")
    assert uid.mark_synced("27", "lab", root=other)                   # 另一台没见到对方的账
    import json
    ids = [json.loads(l)["id"] for p in (tmp_path, other) for l in (p / "27.jsonl").read_text().splitlines() if l.strip()]
    assert len(ids) == 2 and len(set(ids)) == 2


# ───────────────────────── 册名规整（朱楓林集册 1，12-14） ─────────────────────────

def _books(monkeypatch, table):
    monkeypatch.setattr("guji_manager.u_migrate.books_table", lambda fb: table)


def test_canon_book_follows_books_yaml(fb, monkeypatch):
    from guji_manager.uid.names import canon_book
    _books(monkeypatch, [("1", ["01", "001"]), ("2", ["02"])])
    assert canon_book("01") == "1" and canon_book("001") == "1" and canon_book("1") == "1"
    assert canon_book("02") == "2"
    _books(monkeypatch, [("01", ["vol01"])])                 # 史記／殿本现名带 0：不能一刀切去掉前导 0
    assert canon_book("vol01") == "01" and canon_book("01") == "01"
    _books(monkeypatch, [])
    assert canon_book("01") == "01"                           # 没有册 yaml：原样


def test_init_and_advance_use_current_name(fb, monkeypatch):
    _books(monkeypatch, [("1", ["01"])])
    char, cord = _char_cord({1: col(1, 1, "天地")})
    char = {"pages": [{"page": 1, "columns": [{"cells": [{"a": "1:1:1", "c": "天"}, {"a": "1:1:2", "c": "地"}]}]}]}
    r = uid.init_from_book_text("01", char, cord)
    assert r["path"].endswith("/1.jsonl") and not (fb / "01.jsonl").exists()
    assert list(Ledger.load("1").u_map(full=True)) == ["1:1:1:1", "1:1:1:2"] or all(k.startswith("1:") for k in Ledger.load("1").u_map(full=True))
    assert all(d["book"] == "1" and d["id"].startswith("uid-1-") for d in Ledger.load("1").lines)


def test_normalize_ledger_merges_mixed_keys_and_dups(fb):
    from guji_manager.uid.ledger import normalize_ledger, write_ledger
    a = make_line("1", 113, "sha", {"1:113:1:1": 7}, ts="2026-12-06T00:00:00Z", by="m1")
    b = make_line("1", 113, "sha", {"01:113:1:1": 7}, ts="2026-12-07T00:00:00Z", by="m2")   # 键写成旧册段
    b["id"] = a["id"]                                          # 同 id（旧名行的 id 来自旧键）
    c = make_line("1", 114, "sha2", {"1:114:1:1": 8})
    led = Ledger("1", fb / "1.jsonl", [a, b, c])
    led.path.parent.mkdir(parents=True, exist_ok=True)
    led.path.write_text("\n".join(json.dumps(d) for d in led.lines) + "\n", encoding="utf-8")
    r = normalize_ledger(led)
    assert r["keys_renamed"] == 1 and r["dropped"] == [a["id"]] and not r["renamed"]
    assert [d["page"] for d in led.lines] == [113, 114]
    assert led.lines[0]["ts"] == "2026-12-07T00:00:00Z"      # 留后者
    assert led.lines[0]["map"] == {"1:113:1:1": 7}
    bak = write_ledger(led)
    assert bak and bak.exists() and len(Ledger.load("1").lines) == 2


def test_normalize_keeps_different_rows(fb):
    from guji_manager.uid.ledger import normalize_ledger
    a = make_line("1", 5, "s1", {"1:5:1:1": 1})
    b = make_line("1", 5, "s2", {"01:5:1:1": 1})               # cells_sha 不同＝真换过切分：都留
    led = Ledger("1", fb / "1.jsonl", [a, b])
    r = normalize_ledger(led)
    assert len(led.lines) == 2 and not r["dropped"] and led.lines[1]["map"] == {"1:5:1:1": 1}


def test_ledger_memo_follows_append_and_matches_scan():
    """12-17：账的 current／cell_of／page 记住表（收单 draft 每条事件查一次，原来每次扫全册）；账行有增就得跟着变。"""
    led = Ledger(B, Path("/nonexistent/uid.jsonl"), [])
    l1 = make_line(B, 1, "sha1", {f"{B}:1:1:1": 10, f"{B}:1:1:2": 11}, ts="t1")
    led.lines.append(l1)
    assert led.cell_of(10) == f"{B}:1:1:1" and led.cell_of(99) is None
    assert led.page(1) is l1 and led.current() == {f"{B}:1:1:1": 10, f"{B}:1:1:2": 11}
    l2 = make_line(B, 1, "sha2", {f"{B}:1:1:1": 10, f"{B}:1:1:3": 12}, ts="t2")        # 同页换了切分：末行说了算
    led.lines.append(l2)
    assert led.cell_of(11) is None and led.cell_of(12) == f"{B}:1:1:3" and led.page(1) is l2
    cur = led.current()
    cur["x"] = 1                                                                      # 返回的是副本，改它不污染记住的表
    assert "x" not in led.current() and "x" not in led.latest().get(1, {}).get("map", {})


def test_verify_catches_stale_tail_row(fb):
    """旧行（ts 更早）被追加到文件尾，会盖过同页较新的行：verify 要报（MBJ 册1 p113，12-16）。"""
    led = Ledger.load(B)
    new = make_line(B, 1, "s2", {f"{B}:1:1:1": 1})
    old = make_line(B, 1, "s1", {f"{B}:1:1:1": 1})
    new["ts"], old["ts"] = "2026-12-07T19:25:28Z", "2026-11-27T19:43:17Z"
    led.append([new, old])
    assert any("比同页更晚的行" in e for e in verify(Ledger.load(B)))


def test_sync_blocks_pack_that_retires_existing_u(fb, monkeypatch):
    """12-22 康熙 03：旧 main 包（叠圈格并成单格）去 sync，会让较新切分里已有的号并掉／消失 → 停下，什么都不写不推；放行口 allow_retire。"""
    from guji_manager.uid import promote
    monkeypatch.setenv("GUJI_WORKSPACE", str(fb))
    MAINL = {"v": "Lnew"}
    calls = []
    monkeypatch.setattr("guji_manager.datastore.packs.main_label", lambda book, *a, **k: MAINL["v"])   # 12-22 起推库的 sync 要核标签＝现行 main 包：新旧两个包各自当 main 时轮流设
    monkeypatch.setattr(promote, "_db", lambda op, book, ws, env: (calls.append(op), (True, ""))[1])
    import guji_manager._cv as _cv
    monkeypatch.setattr(_cv, "ProductStore", lambda *a, **k: FakeStore())
    monkeypatch.setattr("guji_manager.uid.booktext.required", lambda led: False)
    two = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 250), "玄")]
    uid.init_from_book_text(B, *_char_cord({1: two}))
    split = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
             Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄")]
    sp_boxes = {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in split}
    state = {"cells": split, "boxes": sp_boxes, "sha": "shaNew+p1"}

    def cut(store, book, pg, with_chars=True):
        c = state["cells"]
        return source.PageCut(pg, state["sha"], c, {x.id: [x.box[0], x.box[1], x.box[2] - x.box[0], x.box[3] - x.box[1]] for x in c})
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: state["sha"])
    monkeypatch.setattr(source, "from_products", cut)
    r = promote.sync(B, "Lnew", str(fb), products="local")             # 新切分：拆格（split_from，没有合并）→ 正常入账
    assert r["status"] == "entered" and r["entered"] == 1
    before = len(uid.Ledger.load(B).lines)
    calls.clear()
    state.update(cells=two, sha="shaOld+p1")                           # 旧包：把拆开的并回单格
    MAINL["v"] = "Lold"
    r = promote.sync(B, "Lold", str(fb), products="local")
    assert r["status"] == "blocked_retire" and (r["gone_u"] or r["into_u"])
    assert len(uid.Ledger.load(B).lines) == before and calls == ["pull"]          # 没写账、没推
    MAINL["v"] = "Lold"
    r = promote.sync(B, "Lold", str(fb), products="local", allow_retire=True)     # 人工放行
    assert r["status"] == "entered" and len(uid.Ledger.load(B).lines) == before + 1


def test_advance_reports_reverted_pages(fb, monkeypatch):
    """页已从切分 A 换到 B，再拿 A 入账＝退回旧切分：advance 报 reverted_pages（sync 据此停下）。"""
    one = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地")]
    uid.init_from_book_text(B, *_char_cord({1: one}))
    st = {"sha": "shaA+p1"}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: st["sha"])
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(
        pg, st["sha"], one, {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in one}))
    assert uid.advance(B, FakeStore(), booktext=None)["reverted_pages"] == []
    st["sha"] = "shaB+p1"
    assert uid.advance(B, FakeStore(), booktext=None)["reverted_pages"] == []
    st["sha"] = "shaA+p1"
    assert uid.advance(B, FakeStore(), booktext=None, dry_run=True)["reverted_pages"] == [1]


def test_advance_reports_stack_cells_merged_back(fb, monkeypatch):
    """叠格保护：账里现行是叠格（.1/.2），包里是整格 → stack_pages 报出（sync 据此停下），不并回。"""
    stacked = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2.1", (1000, 150, 1040, 175), "地"),
               Cell(f"{B}:1:1:2.2", (1000, 175, 1040, 200), "玄")]
    whole = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地")]
    st = {"cells": stacked, "sha": "shaS+p1"}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: st["sha"])
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(
        pg, st["sha"], st["cells"], {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in st["cells"]}))
    uid.init_from_book_text(B, *_char_cord({1: stacked}))
    assert uid.advance(B, FakeStore(), booktext=None)["stack_pages"] == []
    st.update(cells=whole, sha="shaW+p1")
    assert uid.advance(B, FakeStore(), booktext=None, dry_run=True)["stack_pages"] == [1]


def test_retire_remaining_only_listed_u_pass(tmp_path):
    from guji_manager.uid import promote as P
    f = tmp_path / "r.tsv"
    f.write_text("u\t理由\n# x\n5\t空号\n7 空号\n", encoding="utf-8")
    allowed = P.load_retire_list(f)
    assert allowed == {5, 7}
    ok = P.retire_remaining({"gone_u": [5, 7], "into_u": [{"u": 5, "into": 9}]}, allowed)
    assert not any(ok.values())
    bad = P.retire_remaining({"gone_u": [5, 8], "into_u": [[9, 1]], "reverted_pages": [3]}, allowed)
    assert bad["gone_u"] == [8] and bad["into_u"] == [[9, 1]] and bad["reverted_pages"] == [3]


# ── 12-22 作废号不许复活：账里写 revived 之前查 book-text 的 u_retired（后汉书 03:127 的 12 格、04:120 的 u39616 撞过）──

def _revive_scenario(fb, monkeypatch):
    """账：旧切分（C0）入「天地玄」（1..3），换成新切分（C1）的一行少了「地」（u2 记 gone，同后汉书 adopt 退役后留下的行）；
    同一份切分（C1）字块戳变了、cv 又切出「地」→ 以 C0 为底，advance 把 u2 配回来，记 revived。"""
    cells3 = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
              Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄")]
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {c.id: i + 1 for i, c in enumerate(cells3)}, boxes=bx(cells3)),
                make_line(B, 1, "C1+p2", {cells3[0].id: 1, cells3[2].id: 3},
                          boxes=bx([cells3[0], cells3[2]]), lineage=[{"u": 2, "gone": True}])])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p3")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p3", cells3, bx(cells3)))
    return led


def _bt(retired):
    from guji_manager.uid import booktext as BT
    return BT.BookTextState(path="fake", u_max=3, retired=set(retired))


def test_advance_revive_refused_when_in_book_text_retired(fb, monkeypatch):
    """后汉书 03:127：要复活的号在书文 u_retired 里 → 拒写（账一行不加），提示发新号。"""
    from guji_manager.uid.booktext import ReviveInRetired
    led = _revive_scenario(fb, monkeypatch)
    n = len(led.lines)
    for dry in (True, False):
        with pytest.raises(ReviveInRetired, match="u_retired"):
            uid.advance(B, FakeStore(), booktext=_bt({2}), dry_run=dry)
    assert len(Ledger.load(B).lines) == n


def test_advance_revive_passes_when_not_retired_in_book_text(fb, monkeypatch):
    """康熙 03 的正常复活：书文没作废这个号 → 照常记 revived。"""
    _revive_scenario(fb, monkeypatch)
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    assert r["entered"] == 1 and r["via"].get("revived") == 1
    led = Ledger.load(B)
    assert led.page(1)["map"][f"{B}:1:1:2"] == 2 and {"u": 2, "revived": True, "same_cell": True} in led.page(1)["lineage"]
    assert verify(led) == []


def test_advance_revive_stops_when_book_text_unreadable(fb, monkeypatch):
    from guji_manager.uid.booktext import ReviveInRetired
    led = _revive_scenario(fb, monkeypatch)
    n = len(led.lines)
    with pytest.raises(ReviveInRetired, match="读不到 book-text"):
        uid.advance(B, FakeStore(), booktext=None)
    assert len(Ledger.load(B).lines) == n
    monkeypatch.setenv("GUJI_UID_SKIP_RETIRED_CHECK", "1")        # 逃生口已删（12-28）：设了报错
    with pytest.raises(SystemExit, match="GUJI_UID_SKIP_RETIRED_CHECK"):
        uid.advance(B, FakeStore(), booktext=None)


def test_advance_revive_passes_when_book_text_confirmed_absent(fb, monkeypatch):
    """12-27 全上古 001：load 返回 None＝确认没有这册（新书），作废号只看账，不该停；读不到（抛异常）才停。"""
    from guji_manager.uid import booktext as BT
    _revive_scenario(fb, monkeypatch)
    monkeypatch.setattr(BT, "load", lambda *a, **k: None)
    monkeypatch.setattr(BT, "required", lambda led: False)
    assert uid.advance(B, FakeStore())["entered"] == 1


def test_check_revive_absent_unit():
    from guji_manager.uid.booktext import ReviveInRetired, check_revive
    check_revive("x", [5], None, absent=True)
    with pytest.raises(ReviveInRetired, match="读不到 book-text"):
        check_revive("x", [5], None)


def test_check_revive_unit():
    from guji_manager.uid.booktext import ReviveInRetired, check_revive
    check_revive("x", [], None)                                   # 没有要复活的：不查
    check_revive("x", [5], _bt({6}))
    with pytest.raises(ReviveInRetired, match="发新号"):
        check_revive("x", [5, 6], _bt({6}))


# ── 12-22 拆页重拆换图：平移表 --shift（汉书 13/23、新唐书；CV0 提案，GM2 实现）──

def _shift_scenario(monkeypatch, dx=106.0, grid=14):
    """旧账一页 grid 格（竖排一列），新图把整页框右移 dx（旧坐标 + dx = 新坐标）；新切分是同样的格、框已在新坐标。"""
    old = [Cell(f"{B}:1:1:{i + 1}", (1000, 100 + 60 * i, 1040, 150 + 60 * i), "天地玄黃宇宙洪荒日月盈昃"[i % 12]) for i in range(grid)]
    new = [Cell(c.id, (c.box[0] - dx, c.box[1], c.box[2] - dx, c.box[3]), c.c) for c in old]   # 旧左−新左＝dx → 新＝旧−dx
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {c.id: i + 1 for i, c in enumerate(old)}, boxes=bx(old))])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C9+p9")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, "C9+p9", new, bx(new)))
    return led


def test_advance_stops_on_systematic_shift_without_table(fb, monkeypatch):
    """整页框平移 106px、没给平移表：停（ShiftSuspect），账一行不加，提示补 --shift。"""
    led = _shift_scenario(monkeypatch)
    n = len(led.lines)
    with pytest.raises(uid.ShiftSuspect, match="--shift"):
        uid.advance(B, FakeStore(), booktext=None)        # 缺省（正式入账路径）整册停
    assert len(Ledger.load(B).lines) == n
    with pytest.raises(uid.ShiftSuspect):
        uid.advance(B, FakeStore(), booktext=None, dry_run=True)
    r = uid.advance(B, FakeStore(), booktext=None, skip_shift_suspect=True)               # 执行机路径：只跳过该页、列出
    assert list(r["shift_suspect"]) == [1] and len(Ledger.load(B).lines) == n


def test_advance_with_shift_inherits_all_u_and_records_shift(fb, monkeypatch):
    """给了平移表：旧框先平移再配，14 格全继承原号，账行记 shift；verify 过。"""
    _shift_scenario(monkeypatch)
    r = uid.advance(B, FakeStore(), booktext=None, shift={1: (-106.0, 0.0)})
    assert r["entered"] == 1 and not r["gone_u"]
    d = Ledger.load(B).page(1)
    assert sorted(d["map"].values()) == list(range(1, 15)) and d["shift"]["dx"] == -106.0
    assert verify(Ledger.load(B)) == []


def test_advance_skip_shift_check_env(fb, monkeypatch):
    _shift_scenario(monkeypatch)
    monkeypatch.setenv("GUJI_UID_SKIP_SHIFT_CHECK", "1")
    with pytest.raises(SystemExit, match="GUJI_UID_SKIP_SHIFT_CHECK"):      # 逃生口 12-28 已删：设了报错
        uid.advance(B, FakeStore(), booktext=None)


def test_load_shift_table_both_formats(tmp_path):
    from guji_manager.uid.shift import load_shift_table
    a = tmp_path / "a.tsv"
    a.write_text("册\t页\tdx\tdy\n13\t2\t106\t0\n23\t6\t-5\t3\n", encoding="utf-8")
    assert load_shift_table(a, "13") == {2: (106.0, 0.0)}
    b = tmp_path / "b.tsv"
    b.write_text("书\t册\t新页表\t页号\t页序\t类\t旧crop\t新crop\t旧sha\t新sha\n"
                 "汉书\t13\tr1\t2\t0002a\t中缝\t[300, 10, 1, 1]\t[194, 10, 1, 1]\tx\ty\n"
                 "新唐书\t13\tr1\t2\t0002a\t中缝\t[1, 1, 1, 1]\t[2, 2, 1, 1]\tx\ty\n", encoding="utf-8")
    assert load_shift_table(b, "13", "汉书") == {2: (106.0, 0.0)}


def test_load_shift_table_duplicate_page_errors(tmp_path):
    """同页先后换过几次裁切框（汉书 13:0482b）：一页只许一行，出现第二行报错，并给出合成值供核对。"""
    from guji_manager.uid.shift import load_shift_table
    f = tmp_path / "c.tsv"
    f.write_text("书\t册\t页\t旧crop\t新crop\n汉书\t13\t3\t[300, 10, 1, 1]\t[202, 10, 1, 1]\n汉书\t13\t3\t[202, 10, 1, 1]\t[66, 10, 1, 1]\n",
                 encoding="utf-8")
    with pytest.raises(SystemExit, match="一页只许一行") as e:
        load_shift_table(f, "13", "汉书")
    assert "dx=234" in str(e.value)
    g = tmp_path / "d.tsv"
    g.write_text("册\t页\tdx\tdy\n13\t3\t98\t0\n13\t3\t136\t0\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="第 3 页 2 行"):
        load_shift_table(g, "13")


def test_advance_shift_that_does_not_align_errors(fb, monkeypatch):
    """平移量没让旧框对上新切分（如只给了最后一次的 98、真实是 234）：停，账一行不加。"""
    led = _shift_scenario(monkeypatch, dx=106.0)
    n = len(led.lines)
    with pytest.raises(SystemExit, match="没让旧框对上"):
        uid.advance(B, FakeStore(), booktext=None, shift={1: (-30.0, 0.0)})
    assert len(Ledger.load(B).lines) == n


def test_advance_reports_book_text_u_over_ledger_umax(fb, monkeypatch, capsys):
    """book-text 号（u_max 7）高过账 u_max（3）：发号照取大、结果带 u_max_gap，stderr 提示 set-umax；GUJI_UID_STRICT_UMAX=1 则停。"""
    bt = _bt_scenario(fb, monkeypatch)
    with monkeypatch.context() as m:
        m.setenv("GUJI_UID_STRICT_UMAX", "1")
        with pytest.raises(SystemExit, match="set-umax"):
            uid.advance(B, FakeStore(), booktext=bt)
    r = uid.advance(B, FakeStore(), booktext=bt)
    assert r["u_max_gap"] == 4
    assert "set-umax" in capsys.readouterr().err


def test_set_umax_line_raises_ledger_umax(fb):
    cells = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天")]
    char, cord = _char_cord({1: cells})
    uid.init_from_book_text(B, char, cord)
    led = Ledger.load(B)
    top = led.u_max()
    line = make_line(B, 0, None, {}, lineage=[], src="set-umax")
    line["u_max"] = top + 50
    led.append([line])
    led2 = Ledger.load(B)
    assert led2.u_max() == top + 50 and verify(led2) == []
    assert led2.current() == led.current()


def test_rebind_restores_book_text_u_when_original_is_gone(fb):
    """书文用 u1，账把该格换成 u9、u1 记 gone 没人用 → rebind 追加一行换回 u1、u9 记 gone；u1 在 u_retired 里则不动。"""
    from guji_manager.uid import rebind
    cells = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 200, 1040, 250), "玄")]
    char, cord = _char_cord({1: cells})
    uid.init_from_book_text(B, char, cord)
    led = Ledger.load(B)
    last = led.page(1)
    umap = dict(last["map"])
    book_u = umap[f"{B}:1:1:2"]
    for c_, k_ in zip(char["pages"][0]["columns"][0]["cells"], (f"{B}:1:1:1", f"{B}:1:1:2")):
        c_["u"] = umap[k_]
    umap[f"{B}:1:1:2"] = 99
    led.append([make_line(B, 1, last["cells_sha"], umap, boxes=last.get("boxes"), chars=last.get("chars"),
                          lineage=[{"u": book_u, "gone": True}, {"u": 99, "new": True}])])
    lines, rep = rebind.plan(Ledger.load(B), char)
    assert [x["cell"] for x in rep["换回"]] == [f"{B}:1:1:2"] and lines[0]["map"][f"{B}:1:1:2"] == book_u
    char2 = dict(char, u_retired=[{"u": book_u, "gone": True}])
    lines2, rep2 = rebind.plan(Ledger.load(B), char2)
    assert not lines2 and "u_retired" in rep2["不动"][0]["why"]


def test_verify_ignores_superseded_alias_row(fb):
    """同页同 for_sha 的别名行有更新的一行取代它时，旧别名行里主行已没有的 u 不再报（脉经 2 册 p42，12-23）。"""
    cells = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 200, 1040, 250), "玄")]
    char, cord = _char_cord({1: cells})
    uid.init_from_book_text(B, char, cord)
    led = Ledger.load(B)
    main = led.page(1)
    k1, k2 = list(main["map"])
    old = make_line(B, 1, "X@alt1", {k1: main["map"][k1], k2: 99}, src="alt-view", ts="2026-12-05T00:00:00Z")
    old.update(view="alt_cand", for_sha=main["cells_sha"])
    led.append([old])
    assert any("别名行有主行没有" in e for e in verify(Ledger.load(B)))
    new = make_line(B, 1, "X@alt1", {k1: main["map"][k1], k2: main["map"][k2]}, src="alt-view", ts="2026-12-11T00:00:00Z")
    new.update(view="alt_cand", for_sha=main["cells_sha"])
    led2 = Ledger.load(B)
    led2.append([new])
    assert verify(Ledger.load(B)) == []


def test_retire_plan_classify_keeps_used_and_referenced():
    from guji_manager.uid.retire_plan import classify
    r = classify([5, 6, 7, 8], {6}, {"决定": {7}, "待审": {7, 8}, "事件锚": set()})
    assert r["可退"] == [5]
    assert r["保留"] == {6: ["书文在用"], 7: ["决定", "待审"], 8: ["待审"]}


def test_advance_skip_shift_suspect_enters_other_pages(fb, monkeypatch):
    """疑似平移的页只跳过它自己（执行机收尾前本机入账用，CV0 12-23 汉书12 p36 一页拖得整册不入账、p20 带 u 裁定绑丢）。"""
    led = _shift_scenario(monkeypatch)
    old2 = [Cell(f"{B}:2:1:{i + 1}", (1000, 100 + 60 * i, 1040, 150 + 60 * i), "天地玄黃"[i % 4]) for i in range(4)]
    new2 = old2[:1] + [Cell(f"{B}:2:1:{i + 1}", c.box, c.c) for i, c in enumerate(old2[1:], start=1)]
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led.append([make_line(B, 2, "D0+p0", {c.id: 100 + i for i, c in enumerate(old2)}, boxes=bx(old2))])
    prev_from = source.from_products
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1, 2])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C9+p9" if pg == 1 else "D9+p9")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: prev_from(store, book, pg) if pg == 1
                        else source.PageCut(pg, "D9+p9", new2, bx(new2)))
    with pytest.raises(uid.ShiftSuspect):
        uid.advance(B, FakeStore(), booktext=None, dry_run=True)
    r = uid.advance(B, FakeStore(), booktext=None, skip_shift_suspect=True)
    assert list(r["shift_suspect"]) == [1] and r["entered"] == 1
    led2 = Ledger.load(B)
    assert led2.page(1)["cells_sha"] == "C0+p0"                       # 可疑页没入
    assert led2.page(2)["cells_sha"] == "D9+p9" and sorted(led2.page(2)["map"].values()) == [100, 101, 102, 103]


def _pt(*rows):
    return {"pages": [{"seq": s, "page": p, "sha256": sh, "src": src, "ops": ops} for s, p, sh, src, ops in rows]}


def test_shift_from_tables():
    from guji_manager.uid.shift import shift_from_tables
    old = _pt(("0462a", 36, "a", "s1:x", [{"crop": [2150, 368, 1802, 2608]}]), ("0462b", 37, "b", "s1:x", [{"crop": [348, 368, 1802, 2608]}]))
    new = _pt(("0462a", 36, "a2", "s1:x", [{"crop": [2058, 368, 1894, 2608]}]), ("0462b", 37, "b", "s1:x", [{"crop": [348, 368, 1802, 2608]}]))
    assert shift_from_tables(old, new) == {36: (92.0, 0.0)}
    assert shift_from_tables(old, new, {37}) == {}
    new2 = _pt(("0462a", 36, "a2", "s1:x", [{"crop": [2058, 368, 1894, 2608]}, {"manual": "重裁", "by": "x"}]))
    assert shift_from_tables(old, new2) == {36: (92.0, 0.0)}      # manual 只是说明


def test_shift_from_tables_refuses_resize_and_new_source():
    from guji_manager.uid.shift import shift_from_tables
    old = _pt(("1a", 1, "a", "s1:x", [{"crop": [0, 0, 10, 10]}]))
    with pytest.raises(ValueError, match="缩放"):
        shift_from_tables(old, _pt(("1a", 1, "b", "s1:x", [{"crop": [5, 0, 10, 10]}, {"resize": [5, 5]}])))
    with pytest.raises(ValueError, match="来源图变了"):
        shift_from_tables(old, _pt(("1a", 1, "b", "s1:y", [{"crop": [5, 0, 10, 10]}])))




def test_promote_path_stops_on_shifted_page(fb, monkeypatch):
    """标 main／uidsync／hooks 不带旗调 advance：遇平移页必须停（不能只跳过照样标 main）。"""
    _shift_scenario(monkeypatch)
    import inspect
    assert inspect.signature(uid.advance).parameters["skip_shift_suspect"].default is False
    with pytest.raises(uid.ShiftSuspect):
        uid.advance(B, FakeStore(), booktext=None, src="promote", label="x")


def test_strict_shift_pins_fails_when_boxless_pin_on_skipped_page(fb, monkeypatch):
    """严格模式：跳过平移页、页上有带 u 不带框的钉 → 失败且账不动；没有这类钉照常只跳过。"""
    led = _shift_scenario(monkeypatch)
    n = len(led.lines)
    r = uid.advance(B, FakeStore(), booktext=None, skip_shift_suspect=True, strict_shift_pins=lambda pg: [])
    assert list(r["shift_suspect"]) == [1]
    pin = [{"event": "evt_x", "key": f"{B}:1:1:3", "u": 3, "page": 1}]
    with pytest.raises(uid.StrictShiftPinsFail) as ei:
        uid.advance(B, FakeStore(), booktext=None, skip_shift_suspect=True, strict_shift_pins=lambda pg: pin if pg == [1] else [])
    assert ei.value.code == 4 and ei.value.pages == [1] and "带 u 不带框" in ei.value.msg
    assert len(Ledger.load(B).lines) == n


def test_boxless_u_pins_on_pages_unit(monkeypatch, tmp_path):
    from types import SimpleNamespace as NS
    from guji_manager import u_migrate as M, _cv
    from guji_manager.uid import shift_pins as SP
    def ev(i, key, anchor, kind="confirm"):
        return NS(id=i, kind=kind, target=NS(unit="cell", key=key, anchor=anchor))
    evs = [ev("a", "12:36:2:1", {"u": 5}), ev("b", "12:36:2:2", {"u": 6, "bbox": [1, 2, 3, 4]}),
           ev("c", "12:20:8:15", {"u": 9}), ev("d", "13:36:2:1", {"u": 7})]
    class FakeLog:
        events_dir = tmp_path / "events"
        def iter_all(self, raw=False): return iter(evs)
    monkeypatch.setattr(_cv, "EventLog", FakeLog)
    monkeypatch.setattr(M, "anchor_patch_ids", lambda fb, b: set())
    monkeypatch.setattr(M, "books_table", lambda fb: {})
    monkeypatch.setattr(M, "prefix_books", lambda s, t: {})
    import guji_manager.feedback.levels as L
    monkeypatch.setattr(L, "counts_as_pin", lambda e: True)
    r = SP.boxless_u_pins_on_pages("12", [36])
    assert [x["event"] for x in r] == ["a"]


def test_boxless_u_pins_alias_book_segment(monkeypatch, tmp_path):
    """册段是旧名（012）、别名时也要认到现册名；册段先收齐再一次 prefix_books（12-23 CV0）。"""
    from types import SimpleNamespace as NS
    from guji_manager import u_migrate as M, _cv
    from guji_manager.uid import shift_pins as SP
    def ev(i, key, anchor):
        return NS(id=i, kind="confirm", target=NS(unit="cell", key=key, anchor=anchor))
    evs = [ev("a", "12:36:2:1", {"u": 5}), ev("b", "012:36:2:2", {"u": 6}), ev("c", "99:36:2:3", {"u": 7})]
    class FakeLog:
        events_dir = tmp_path / "events"
        def iter_all(self, raw=False): return iter(evs)
    calls = []
    def pb(segs, tbl):
        calls.append(set(segs)); return {"012": "12", "12": "12"}
    monkeypatch.setattr(_cv, "EventLog", FakeLog)
    monkeypatch.setattr(M, "anchor_patch_ids", lambda fb, b: set())
    monkeypatch.setattr(M, "books_table", lambda fb: {})
    monkeypatch.setattr(M, "prefix_books", pb)
    import guji_manager.feedback.levels as L
    monkeypatch.setattr(L, "counts_as_pin", lambda e: True)
    r = SP.boxless_u_pins_on_pages("12", [36])
    assert sorted(x["event"] for x in r) == ["a", "b"] and len(calls) == 1 and calls[0] == {"12", "012", "99"}


def test_advance_skips_blank_page_without_ledger(fb, monkeypatch):
    """整页每格都标空（c=""）且账里没这页：不发号，记进 blank_pages；有字的页照常发号；c=None（没识字）不算空。"""
    blank = [Cell("volQ:1:1:1", (1000, 100, 1040, 150), ""), Cell("volQ:1:1:2", (1000, 200, 1040, 250), "")]
    text = [Cell("volQ:2:1:1", (1000, 100, 1040, 150), "天"), Cell("volQ:2:1:2", (1000, 200, 1040, 250), "")]
    unknown = [Cell("volQ:3:1:1", (1000, 100, 1040, 150), None)]
    cuts = {1: blank, 2: text, 3: unknown}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1, 2, 3])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: f"sha{pg}")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, f"sha{pg}", cuts[pg], {}))
    r = uid.advance("volQ", FakeStore(), booktext=None, src="promote")
    assert r["blank_pages"] == [1] and r["entered"] == 2
    led = uid.Ledger.load("volQ")
    assert led.page(1) is None and led.page(2) is not None and led.page(3) is not None
    uid.advance("volQ", FakeStore(), booktext=None, src="promote", force=True)        # force 才越过空白页闸
    assert uid.Ledger.load("volQ").page(1) is not None
    monkeypatch.setenv("GUJI_UID_BLANK_GATE", "0")              # 旧开关：设了就报错
    with pytest.raises(SystemExit):
        uid.advance("volQ", FakeStore(), booktext=None, src="promote")


def test_retire_pages_marks_gone_keeps_sha_and_blocks_in_use(fb):
    from guji_manager.uid.cli import retire_pages_lines
    from guji_manager.uid.ledger import verify
    one = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地")]
    two = [Cell(f"{B}:2:1:1", (1000, 100, 1040, 150), "玄"), Cell(f"{B}:2:1:2", (1000, 150, 1040, 200), "黃")]
    uid.init_from_book_text(B, *_char_cord({1: one, 2: two}))
    led = uid.Ledger.load(B)
    before = led.u_max()
    us2 = set(led.page(2)["map"].values())
    lines, probs = retire_pages_lines(led, [2], "看图空白", set(), {"决定": set()})
    assert not probs and len(lines) == 1 and lines[0]["map"] == {} and {x["u"] for x in lines[0]["lineage"]} == us2
    led.append(lines)
    led = uid.Ledger.load(B)
    assert verify(led) == [] and led.u_max() == before and us2 <= set(led.retired()) and led.page(1)["map"]
    # 书文在用／有裁定挂着：整页不退
    lines, probs = retire_pages_lines(led, [1], "x", {next(iter(led.page(1)["map"].values()))}, {})
    assert lines == [] and "不退" in probs[0]


def test_init_from_book_text_runs_first_bind_gate(fb, monkeypatch):
    from guji_manager.uid import first_bind_gate as G
    cells = [Cell(f"{B}:1:2:{i}", (1000, 100 * i, 1040, 100 * i + 50), c) for i, c in enumerate("甲乙丙丁", 1)]
    char, cord = _char_cord({1: cells})
    # 按格号记的裁定其实是隔壁一列的字（整页错一列）
    monkeypatch.setattr(G, "load_rulings", lambda book: [(f"{B}:1:1:{i}", c) for i, c in enumerate("甲乙丙丁", 1)])
    with pytest.raises(SystemExit):
        uid.init_from_book_text(B, char, cord)
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_OK", "1")
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_WHY", "测试")
    assert uid.init_from_book_text(B, char, cord)["cells"] == 4


def test_mixed_pack_columns_detected():
    """字块有 8 列有字、切分只有 7 列有格（候选包只盖了 cell_shrink／char_decide，row_segment 还是旧的）→ 拒入账。"""
    assert source.mixed_columns({1, 2, 3, 4, 5, 6, 7}, {1, 2, 3, 4, 5, 6, 7, 8})
    assert source.mixed_columns({1, 2, 3}, {1, 2, 3}) is None
    assert source.mixed_columns(set(), {1}) is None          # 没有一边的信息不拦
    assert source.mixed_columns({1, 2, 3, 4, 5, 6, 7, 8}, {8}) is None   # 封面页：只有一列有字，不算混拼（三国志 14 p2／p54）


def test_no_manifest_pages_dry_run_warns_real_push_refuses(tmp_path, monkeypatch):
    """cell_shrink 没有 manifest 上游记录：干跑只报 no_manifest_pages，真推账拒，写理由的环境变量可放行。"""
    import pytest
    cells = [Cell("2:3:1:1", (0, 0, 10, 10), "甲")]
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "shaZ")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, "shaZ", cells, {"2:3:1:1": [0, 0, 10, 10]}, no_manifest=True))
    monkeypatch.delenv("GUJI_UID_NO_MANIFEST_WHY", raising=False)
    r = uid.advance("2", object(), [3], root=tmp_path, booktext=None, dry_run=True)
    assert r["no_manifest_pages"] == [3]
    with pytest.raises(SystemExit):
        uid.advance("2", object(), [3], root=tmp_path, booktext=None)
    monkeypatch.setenv("GUJI_UID_NO_MANIFEST_WHY", "老产物无 manifest，已核过")      # 放行口 12-28 已删：设了报错
    with pytest.raises(SystemExit, match="GUJI_UID_NO_MANIFEST_WHY"):
        uid.advance("2", object(), [3], root=tmp_path, booktext=None)


def test_text_fallback_needs_position():
    """字兜底只凭字相同不挂：版心格 u19873「全」与正文 85:1:19b「全」两框不重叠、不同列 → 退旧发新（12-24 三国志 14）。"""
    old = [Cell(f"{B}:85:8:5", (0, 0, 10, 10), "全")]
    new = [Cell(f"{B}:85:1:19b", (500, 500, 510, 510), "全")]
    m = match_page(old, {old[0].id: 19873}, new, Ctr(30000))
    assert m.map == {f"{B}:85:1:19b": 30001} and {"u": 19873, "gone": True} in m.lineage
    assert not m.via.get("text")
    # 同列相邻、框没对上（补字后整列顺移）仍可兜底
    old = [Cell(f"{B}:1:1:{i}", (0, i * 20, 10, i * 20 + 10), c) for i, c in enumerate("天地玄", 1)]
    new = [Cell(f"{B}:1:1:{i}", (0, i * 20 + 500, 10, i * 20 + 510), c) for i, c in enumerate("天玄", 1)]
    m = match_page(old, {c.id: 10 + i for i, c in enumerate(old)}, new, Ctr(30000))
    assert m.map[f"{B}:1:1:1"] == 10


def test_enter_page_zero_cell_row_falls_back(tmp_path):
    """promote 按 0 格进账（旧号全记 gone）后再 advance：对照底取上一份有格的行，旧号复活，不重发新号（三国志 14 p2／p54）。"""
    from guji_manager.uid import enter_page
    from guji_manager.uid.source import PageCut
    led = Ledger.load("9", tmp_path)
    cid = "9:2:8:1"
    box = {cid: [100, 100, 50, 50]}
    led.lines.append(make_line("9", 2, "s1", {cid: 321}, boxes=box, chars={cid: "題"}))
    led.lines.append(make_line("9", 2, "s0", {}, lineage=[{"u": 321, "gone": True}], src="promote"))
    cut = PageCut(2, "s2", [Cell(cid, (100, 100, 150, 150), "題")], box)
    d = enter_page(led, cut, Ctr(40000))
    assert d["map"] == {cid: 321}
    assert {"u": 321, "revived": True} in d["lineage"] and not any(x.get("gone") for x in d["lineage"])


def test_rebind_alias_rows_follow_and_pending_blocks(tmp_path):
    """uid rebind：主行 B→A 时别名行（alt-view）里的 B 同次换成 A，否则 verify 报「别名行有主行没有的 u」（三国志 9:104:1:8）；
    账里该格的 B 挂着待审卡就不动（卡跟 u 走，WYG 12-25）。"""
    from guji_manager.uid import rebind
    from guji_manager.uid.ledger import verify
    led = Ledger.load("9", tmp_path)
    c1, c2 = "9:2:8:1", "9:2:8:2"
    led.lines.append(make_line("9", 2, "s0", {c1: 5, c2: 6}, chars={c1: "題", c2: "目"}))
    main = make_line("9", 2, "s1", {c1: 50, c2: 60}, chars={c1: "題", c2: "目"},
                     lineage=[{"u": 5, "gone": True}, {"u": 6, "gone": True}])
    led.lines.append(main)
    v = make_line("9", 2, "s1@alt", {c1: 50, c2: 60}, src="alt-view")
    v["view"] = "alt_cand"
    v["for_sha"] = "s1"
    v["ts"] = "2026-01-01T00:00:00Z"
    v["id"] = v["id"] + "-alt_cand"
    led.lines.append(v)
    char = {"pages": [{"columns": [{"cells": [{"a": "2:8:1", "u": 5, "c": "題"}, {"a": "2:8:2", "u": 6, "c": "目"}]}]}]}
    lines, rep = rebind.plan(led, char)
    assert len(rep["换回"]) == 2 and len(lines) == 2 and lines[1].get("view") == "alt_cand"
    assert set(lines[1]["map"].values()) == {5, 6}
    led.lines.extend(lines)
    assert verify(led) == []
    led2 = Ledger.load("9", tmp_path)
    led2.lines.extend([led.lines[0], main, v])
    lines3, rep3 = rebind.plan(led2, char, pending_u={50: "pi_x"})
    assert [x["cell"] for x in rep3["换回"]] == [c2] and "待审卡" in rep3["不动"][0]["why"]


def test_enter_page_retire_blank_row_is_not_fallen_back(tmp_path):
    """uid retire-pages 有意退的空白页（src=retire-blank，map 空）：不当 promote 的 0 格行回退，旧号不复活（史記 12 页，12-25 SJ 核出）。"""
    from guji_manager.uid import enter_page
    from guji_manager.uid.source import PageCut
    led = Ledger.load("9", tmp_path)
    cid = "9:2:8:1"
    box = {cid: [100, 100, 50, 50]}
    led.lines.append(make_line("9", 2, "s1", {cid: 321}, boxes=box, chars={cid: "題"}))
    led.lines.append(make_line("9", 2, "s0", {}, lineage=[{"u": 321, "gone": True, "why": "blank_page"}], src="retire-blank"))
    cut = PageCut(2, "s2", [Cell(cid, (100, 100, 150, 150), "題")], box)
    d = enter_page(led, cut, Ctr(40000))
    assert d["map"] == {cid: 40001} and not any(x.get("revived") for x in d["lineage"])


def test_rebind_plan_unretire_conditions(tmp_path):
    """撤销误退役（uid rebind）：格、字没变、旧号 gone 且无人用 → 换回；字不同 → 不动。"""
    from guji_manager.uid import rebind
    led = Ledger.load("9", tmp_path)
    c1, c2 = "9:2:8:1", "9:2:8:2"
    led.lines.append(make_line("9", 2, "s0", {c1: 5, c2: 6}, chars={c1: "題", c2: "目"}))
    led.lines.append(make_line("9", 2, "s1", {c1: 50, c2: 60}, chars={c1: "題", c2: "目"},
                               lineage=[{"u": 5, "gone": True}, {"u": 6, "gone": True}]))
    char = {"pages": [{"columns": [{"cells": [{"a": "2:8:1", "u": 5, "c": "題"}, {"a": "2:8:2", "u": 6, "c": "日"}]}]}]}
    lines, rep = rebind.plan(led, char)
    assert [x["cell"] for x in rep["换回"]] == [c1] and "字不同" in rep["不动"][0]["why"]
    assert lines[0]["map"][c1] == 5 and lines[0]["map"][c2] == 60


def test_split_keeps_u_on_largest_overlap_kid():
    """旧格一个整框，新切分补出细「一」在前、真字在后：旧号跟与旧框重叠最大的真字，不给读序最先的细条（脉经 4:62:3）。"""
    old = [Cell(f"{B}:62:3:15", (1830, 2998, 2005, 3244), "針")]
    new = [Cell(f"{B}:62:3:15", (1836, 3015, 1988, 3037), None), Cell(f"{B}:62:3:16", (1836, 3063, 1993, 3228), "針")]
    m = match_page(old, {old[0].id: 14298}, new, Ctr(19857))
    assert m.map[f"{B}:62:3:16"] == 14298 and m.map[f"{B}:62:3:15"] == 19858


def test_split_halves_thin_one_before_real_char():
    """脉经 6:11:9：旧夹注半格 17a「云」（高 135），新切分在它位置补出细「一」17a（高 15）、「云」挪到 18a：旧号跟「云」，不给先读的细「一」。"""
    old = [Cell(f"{B}:11:9:17a", (710, 3253, 797, 3388), "云")]
    new = [Cell(f"{B}:11:9:17a", (727, 3253, 796, 3268), None), Cell(f"{B}:11:9:18a", (711, 3308, 795, 3388), "云")]
    m = match_page(old, {old[0].id: 1617}, new, Ctr(10545))
    assert m.map[f"{B}:11:9:18a"] == 1617 and m.map[f"{B}:11:9:17a"] == 10546


def test_split_halves_equal_keeps_first_read():
    """寻常整格拆成两个夹注半格（大小相当）：照规范先读的一半沿用，不受上一条影响。"""
    old = [Cell(f"{B}:5:3:7", (100, 100, 200, 300), "甲")]
    new = [Cell(f"{B}:5:3:7a", (150, 100, 200, 300), "甲"), Cell(f"{B}:5:3:7b", (100, 100, 148, 300), "乙")]
    m = match_page(old, {old[0].id: 77}, new, Ctr(1000))
    assert m.map[f"{B}:5:3:7a"] == 77


# ── 12-28 advance 复活口径：现行号优先 → 人换过号永不复活 → 同格复活 → 发新号 → 旧号带用户裁定停 ──

def test_advance_keeps_current_number_on_cell_hanshu41_109(fb, monkeypatch):
    """汉书 41:109 重演：旧号 2 在这一格已被换成现行号 50（remap-page 记 2 gone），advance 不许把 2 拉回、作废 50。"""
    cells3 = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
              Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄")]
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {c.id: i + 1 for i, c in enumerate(cells3)}, boxes=bx(cells3)),
                make_line(B, 1, "C1+p2", {cells3[0].id: 1, cells3[1].id: 50, cells3[2].id: 3}, boxes=bx(cells3),
                          lineage=[{"u": 2, "gone": True}, {"u": 50, "new": True}], src="remap-page")])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p3")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p3", cells3, bx(cells3)))
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    pg = Ledger.load(B).page(1)
    assert pg["map"][f"{B}:1:1:2"] == 50
    assert not any(x.get("revived") for x in pg["lineage"]) and r["via"].get("revived", 0) == 0


def test_advance_human_renumbered_old_number_never_revives(fb, monkeypatch):
    """remap-page 换掉的旧号：这一格已无现行号（被退）、同格也不复活，发新号并列旧号→新号。"""
    led = _revive_scenario(fb, monkeypatch)
    from guji_manager.uid.ledger import make_line as ml
    led.append([ml(B, 1, "C1+p2", dict(led.page(1)["map"]), boxes=led.page(1).get("boxes"),
                   lineage=[{"u": 2, "gone": True}], src="remap-page")])
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    pg = Ledger.load(B).page(1)
    nu = pg["map"][f"{B}:1:1:2"]
    assert nu != 2 and nu > 3 and r["via"].get("revived", 0) == 0
    assert any(x.get("renumbered_from") == 2 for x in pg["lineage"])


def test_advance_ordinary_missed_cut_comes_back_revives_same_cell(fb, monkeypatch):
    """普通漏切又切回来：同页同格、书文没作废 → 复活并记 same_cell。"""
    _revive_scenario(fb, monkeypatch)
    uid.advance(B, FakeStore(), booktext=_bt(set()))
    pg = Ledger.load(B).page(1)
    assert pg["map"][f"{B}:1:1:2"] == 2 and {"u": 2, "revived": True, "same_cell": True} in pg["lineage"]


def test_advance_different_cell_gets_new_number_or_stops_on_user_ruling(fb, monkeypatch):
    """换格：发新号并列「旧号→新号」；旧号带用户裁定 → 停（ReviveBlocked），账不加行。"""
    _revive_scenario(fb, monkeypatch)
    monkeypatch.setattr(uid, "_same_cell", lambda *a, **k: False)
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {2: ("地", "human")})
    n = len(Ledger.load(B).lines)
    with pytest.raises(uid.ReviveBlocked, match="用户裁定"):
        uid.advance(B, FakeStore(), booktext=_bt(set()))
    assert len(Ledger.load(B).lines) == n
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {2: ("地", "ai")})
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    pg = Ledger.load(B).page(1)
    assert pg["map"][f"{B}:1:1:2"] > 3 and r["via"].get("revived", 0) == 0
    assert any(x.get("renumbered_from") == 2 for x in pg["lineage"])


def test_advance_carries_table_cells_not_in_cut(fb, monkeypatch):
    """史記 08–14 表格格补账后：切分产物里没有表格格，advance 不能把它们记 gone，原样带过去（page 内 u 不变、不进作废号）。"""
    cells2 = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地")]
    tk = f"{B}:1:1010101:1"
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {cells2[0].id: 1, cells2[1].id: 2, tk: 77}, boxes={**bx(cells2), tk: [10, 10, 30, 30]})])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p0")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p0", cells2, bx(cells2)))
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    led = Ledger.load(B)
    pg = led.page(1)
    assert pg["map"][tk] == 77 and pg["boxes"][tk] == [10, 10, 30, 30]
    assert 77 not in led.retired() and r["via"].get("table_kept") == 1 and not r.get("gone_u")
    assert verify(led) == []


def test_advance_stops_when_book_text_cell_uses_retired_u_with_char(fb, monkeypatch):
    """作废号上又给了字：书文某格带着账里作废的号和实字 → 入账前停；作废号在账里已复活的不算。"""
    from guji_manager.uid import booktext as BT
    led = _revive_scenario(fb, monkeypatch)       # u2 在账里 gone
    bt = BT.BookTextState(path="fake", u_max=3, retired={2}, cells={1: [(1, None, "天"), (2, None, "地")]})
    n = len(Ledger.load(B).lines)
    with pytest.raises(SystemExit, match="作废号上又给了字"):
        uid.advance(B, FakeStore(), booktext=bt, dry_run=True)
    assert len(Ledger.load(B).lines) == n
    bt2 = BT.BookTextState(path="fake", u_max=3, retired={2}, cells={1: [(1, None, "天"), (2, None, "□")]})
    with pytest.raises(BT.ReviveInRetired):         # 没有实字 → 不是这条；仍走复活检查
        uid.advance(B, FakeStore(), booktext=bt2, dry_run=True)


def _half_scenario(monkeypatch, cut_ids):
    """殿本 21:225 / 30:140：账里 :2（u2，有框）加 :2b（u4，没框，adopt 记的）；包切分换成 cut_ids。"""
    bx = {f"{B}:1:1:1": [1000, 100, 40, 50], f"{B}:1:1:2": [1000, 150, 40, 100], f"{B}:1:1:3": [1000, 250, 40, 50]}
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2, f"{B}:1:1:3": 3}, boxes=bx),
                make_line(B, 1, "C0+p0", {f"{B}:1:1:1": 1, f"{B}:1:1:2": 2, f"{B}:1:1:2b": 4, f"{B}:1:1:3": 3},
                          boxes=bx, lineage=[{"u": 4, "new": True}], src="adopt-book-text")])
    cb = {"1": [1000, 100, 40, 50], "2": [1000, 150, 40, 100], "2a": [1000, 150, 40, 50], "2b": [1000, 200, 40, 50], "3": [1000, 250, 40, 50]}
    cells = [Cell(f"{B}:1:1:{k}", (cb[k][0], cb[k][1], cb[k][0] + cb[k][2], cb[k][1] + cb[k][3]), c) for k, c in cut_ids]
    boxes = {c.id: cb[c.id.split(":")[-1]] for c in cells}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p0")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p0", cells, boxes))


def test_advance_keeps_half_cell_when_pack_cell_is_whole(fb, monkeypatch):
    """账里 :2＋:2b，包仍是整格 :2：:2b 的号带过去，不退役。"""
    _half_scenario(monkeypatch, [("1", "天"), ("2", "卷"), ("3", "皆")])
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    led = Ledger.load(B)
    pg = led.page(1)
    assert pg["map"][f"{B}:1:1:2"] == 2 and pg["map"][f"{B}:1:1:2b"] == 4 and 4 not in led.retired() and not r["gone_u"]
    assert verify(led) == []


def test_advance_split_whole_into_halves_keeps_both_numbers(fb, monkeypatch):
    """包拆成 :2a／:2b：原号 2 归 2a（旧框重叠），:2b 沿用账里已有的 4，不发新号、不退役。"""
    _half_scenario(monkeypatch, [("1", "天"), ("2a", "卷"), ("2b", "數"), ("3", "皆")])
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    led = Ledger.load(B)
    pg = led.page(1)
    assert pg["map"][f"{B}:1:1:2a"] == 2 and pg["map"][f"{B}:1:1:2b"] == 4 and 4 not in led.retired() and not r["gone_u"]
    assert max(pg["map"].values()) == 4 and verify(led) == []



def test_advance_does_not_rename_key_the_pack_does_not_have(fb, monkeypatch):
    """包还是整格 :2、书文拆了 :2a：账键不跟书文改（账键跟包走），否则下次 advance 报包里的格没有 u。"""
    from guji_manager.uid import booktext as BT
    cells3 = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
              Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄")]
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {c.id: i + 1 for i, c in enumerate(cells3)}, boxes=bx(cells3))])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p0")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p0", cells3, bx(cells3)))
    bt = BT.from_char({"u_max": 3, "pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "u": 1, "c": "天"}, {"a": "1:1:2a", "u": 2, "c": "地"}, {"a": "1:1:3", "u": 3, "c": "玄"}]}]}]}, None)
    uid.advance(B, FakeStore(), booktext=bt)
    pg = Ledger.load(B).page(1)
    assert pg["map"].get(f"{B}:1:1:2") == 2 and f"{B}:1:1:2a" not in pg["map"]
    uid.advance(B, FakeStore(), booktext=bt)                 # 再跑不报「没有 u」


def test_advance_unchanged_page_with_cell_lacking_u_is_named_not_unchanged(fb, monkeypatch):
    """后汉书 05 p1 17b：切分没变、账里却缺包内的格 → 点名停下，不报 unchanged；--force 重入后缺的格发新号。"""
    cells = [Cell(f"{B}:1:1:{k}", (1000, 50 * i, 1040, 50 * i + 50), c) for i, (k, c) in enumerate([("1", "天"), ("2", "地"), ("3", "玄")], 1)]
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C1+p0", {cells[0].id: 1, cells[1].id: 2}, boxes=bx(cells[:2]))])        # 账里没有 :3
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p0")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p0", cells, bx(cells)))
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    assert r["missing_u"] == {1: [f"{B}:1:1:3"]} and r["unchanged"] == 1                # 点名进结果，不报干净的 unchanged
    uid.advance(B, FakeStore(), booktext=_bt(set()), force=True)
    pg = Ledger.load(B).page(1)
    assert pg["map"][f"{B}:1:1:3"] > 2 and pg["map"][f"{B}:1:1:1"] == 1 and pg["map"][f"{B}:1:1:2"] == 2


def test_advance_does_not_rename_key_the_pack_does_not_have(fb, monkeypatch):
    """包还是整格 :2、书文拆了 :2a：账键不跟书文改（账键跟包走），否则下次 advance 报包里的格没有 u。"""
    from guji_manager.uid import booktext as BT
    cells3 = [Cell(f"{B}:1:1:1", (1000, 100, 1040, 150), "天"), Cell(f"{B}:1:1:2", (1000, 150, 1040, 200), "地"),
              Cell(f"{B}:1:1:3", (1000, 200, 1040, 250), "玄")]
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", {c.id: i + 1 for i, c in enumerate(cells3)}, boxes=bx(cells3))])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p0")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p0", cells3, bx(cells3)))
    bt = BT.from_char({"u_max": 3, "pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "u": 1, "c": "天"}, {"a": "1:1:2a", "u": 2, "c": "地"}, {"a": "1:1:3", "u": 3, "c": "玄"}]}]}]}, None)
    uid.advance(B, FakeStore(), booktext=bt)
    pg = Ledger.load(B).page(1)
    assert pg["map"].get(f"{B}:1:1:2") == 2 and f"{B}:1:1:2a" not in pg["map"]
    uid.advance(B, FakeStore(), booktext=bt)                 # 再跑不报「没有 u」


def _split_scenario(monkeypatch, old_cells, new_cells, old_map):
    bx = lambda cs: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs}  # noqa: E731
    led = Ledger.load(B)
    led.append([make_line(B, 1, "C0+p0", old_map, boxes=bx(old_cells))])
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "C1+p0")
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(pg, "C1+p0", new_cells, bx(new_cells)))


def test_split_ledger_only_17a_with_ruling_pack_has_17a_17b(fb, monkeypatch):
    """账里只有 17a（人票挂在它的 u 上），包有 17a＋17b：17a 号不变、票跟着走，17b 发新号。"""
    old = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂")]
    new = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂"), Cell(f"{B}:1:1:17b", (1000, 125, 1040, 150), "傳")]
    _split_scenario(monkeypatch, old, new, {old[0].id: 1, old[1].id: 28})
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {28: ("遂", "human")})
    uid.advance(B, FakeStore(), booktext=_bt(set()))
    m = Ledger.load(B).page(1)["map"]
    assert m[f"{B}:1:1:17a"] == 28 and m[f"{B}:1:1:17b"] > 28 and m[f"{B}:1:1:17b"] != 28


def test_split_whole_17_into_halves_ruling_follows_its_char(fb, monkeypatch):
    """账里整格 17（u28，人裁「傳」），包 17a「遂」＋17b「傳」：旧号按人裁字归 17b，17a 发新号，票不挂到「遂」上。"""
    old = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17", (1000, 100, 1040, 150), "傳")]
    new = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂"), Cell(f"{B}:1:1:17b", (1000, 125, 1040, 150), "傳")]
    _split_scenario(monkeypatch, old, new, {old[0].id: 1, old[1].id: 28})
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {28: ("傳", "human")})
    uid.advance(B, FakeStore(), booktext=_bt(set()))
    m = Ledger.load(B).page(1)["map"]
    assert m[f"{B}:1:1:17b"] == 28 and m[f"{B}:1:1:17a"] != 28


def test_split_whole_17_without_ruling_old_number_goes_to_first_half(fb, monkeypatch):
    """旧号没有人裁字：沿用到先读的那一半（17a），另一半发新号（既有规则：夹注拆半，先读的一半沿用）。"""
    old = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17", (1000, 100, 1040, 150), "遂")]
    new = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂"), Cell(f"{B}:1:1:17b", (1000, 125, 1040, 150), "傳")]
    _split_scenario(monkeypatch, old, new, {old[0].id: 1, old[1].id: 28})
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {})
    uid.advance(B, FakeStore(), booktext=_bt(set()))
    m = Ledger.load(B).page(1)["map"]
    assert m[f"{B}:1:1:17a"] == 28 and m[f"{B}:1:1:17b"] > 28


def test_split_ruling_matches_neither_half_both_new_old_gone(fb, monkeypatch):
    """旧号裁定字与两半都对不上：旧号不挂任何一半，两半都发新号，旧号 gone（拆半裁定不符），结果单列 split_ruling_unmatched。"""
    old = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17", (1000, 100, 1040, 150), "甲")]
    new = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂"), Cell(f"{B}:1:1:17b", (1000, 125, 1040, 150), "傳")]
    _split_scenario(monkeypatch, old, new, {old[0].id: 1, old[1].id: 28})
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {28: ("甲", "human")})
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    led = Ledger.load(B)
    m = led.page(1)["map"]
    assert 28 not in m.values() and m[f"{B}:1:1:17a"] > 28 and m[f"{B}:1:1:17b"] > 28
    assert {x["u"]: x.get("why") for x in led.page(1)["lineage"] if x.get("gone")}[28] == "拆半裁定不符"
    assert r["split_ruling_unmatched_n"] == 1 and r["split_ruling_unmatched"][0]["ruling"] == "甲" and r["split_ruling_unmatched"][0]["page"] == 1
    assert "_split_unmatched" not in led.page(1)


def test_split_ruling_equals_both_halves_old_number_stays_on_first_half(fb, monkeypatch):
    """GM4 12-28：夹注拆半，两半的字都等于裁定字：旧号留在先读的一半（17a），不退号、不丢裁定，也不进 split_ruling_unmatched。"""
    old = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17", (1000, 100, 1040, 150), "遂")]
    new = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂"), Cell(f"{B}:1:1:17b", (1000, 125, 1040, 150), "遂")]
    _split_scenario(monkeypatch, old, new, {old[0].id: 1, old[1].id: 28})
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {28: ("遂", "human")})
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    m = Ledger.load(B).page(1)["map"]
    assert m[f"{B}:1:1:17a"] == 28 and m[f"{B}:1:1:17b"] > 28
    assert r["split_ruling_unmatched_n"] == 0


def test_split_ruling_compared_through_norm_table(fb, monkeypatch):
    """裁定字与半格字只差码位归一表里的异码位：算同字，旧号跟着那一半（17b），不退号。"""
    old = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17", (1000, 100, 1040, 150), "戶")]
    new = [Cell(f"{B}:1:1:1", (1000, 0, 1040, 50), "天"), Cell(f"{B}:1:1:17a", (1000, 100, 1040, 125), "遂"), Cell(f"{B}:1:1:17b", (1000, 125, 1040, 150), "戸")]
    _split_scenario(monkeypatch, old, new, {old[0].id: 1, old[1].id: 28})
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {28: ("戶", "human")})
    monkeypatch.setattr(uid, "_book_same", lambda book: (lambda a, b: a == b or {a, b} == {"戶", "戸"}))
    r = uid.advance(B, FakeStore(), booktext=_bt(set()))
    m = Ledger.load(B).page(1)["map"]
    assert m[f"{B}:1:1:17b"] == 28 and m[f"{B}:1:1:17a"] > 28 and r["split_ruling_unmatched_n"] == 0


def test_cmd_advance_opens_cards_for_split_ruling_unmatched(fb, monkeypatch, capsys):
    """advance 命令层：split_ruling_unmatched 非空且不是干跑，两半各调一次开卡（候选＝原裁定字）；干跑不开。"""
    import argparse
    from guji_manager.uid import cli
    r = {"book": B, "split_ruling_unmatched": [{"page": 1, "u": 28, "ruling": "甲", "halves": {f"{B}:1:1:17a": "遂", f"{B}:1:1:17b": "傳"}}]}
    got = {}
    monkeypatch.setattr("guji_manager.land_web.reopen_cards", lambda ws, tid, cells, root, **kw: got.update(cells=cells, kw=kw) or [{"ok": True} for _ in cells])
    monkeypatch.setattr("guji_manager.uid.archive.ws_id", lambda: "wsX")
    cli._open_split_cards(r, argparse.Namespace(book=B))
    assert [c for _, c in got["cells"]] == [f"{B}:1:1:17a", f"{B}:1:1:17b"] and set(got["kw"]["cands"].values()) == {"甲"}


from guji_manager.uid.booktext import BookTextState as _BTS
_BT0 = _BTS(path="x")      # 书文读到了、里面没有作废号


def _revert_setup(monkeypatch):
    """页 1：切分 A（天地玄黃）→ 换图包 B（框整体挪开、字也不同，号全发新）→ 再回 A。返回 (st, 切分表)。"""
    A = col(1, 1, "天地玄黃")
    Bc = col(1, 1, "宇宙洪荒", x=300)
    cuts = {"shaA+p1": A, "shaB+p1": Bc}
    st = {"sha": "shaA+p1"}

    def _cut(store, book, pg, with_chars=True):
        cs = cuts[st["sha"]]
        return source.PageCut(pg, st["sha"], cs, {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in cs})
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: st["sha"])
    monkeypatch.setattr(source, "from_products", _cut)
    monkeypatch.setattr(uid, "_open_card_us", lambda book, us: set())      # 待审卡：默认没有
    return st, A


def test_advance_restores_numbers_on_revert(fb, monkeypatch):
    """退回旧切分（A→B→A）：照当初那一行还原 格号→u，不发新号，u_max 不涨（12-28 三国志 02 p77 一类）。"""
    st, A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    first = dict(uid.Ledger.load(B).page(1)["map"])
    st["sha"] = "shaB+p1"
    uid.advance(B, FakeStore(), booktext=_BT0)
    mid = uid.Ledger.load(B)
    assert set(mid.page(1)["map"].values()).isdisjoint(first.values())
    top = mid.u_max()
    st["sha"] = "shaA+p1"
    r = uid.advance(B, FakeStore(), booktext=_BT0)
    led = uid.Ledger.load(B)
    assert r["restored_pages"] == [1] and r["reverted_pages"] == [] and r["restore_blocked"] == []
    assert led.page(1)["map"] == first and led.u_max() == top
    assert led.page(1)["via"]["restored"] == 4
    assert not verify(led)


def test_advance_restore_blocked_by_ruling_on_new_numbers(fb, monkeypatch):
    """换图包的新号上已有裁定：整页不入账，原因列出，页仍算 reverted（标 main／sync 照旧停）。"""
    st, A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    st["sha"] = "shaB+p1"
    uid.advance(B, FakeStore(), booktext=_BT0)
    bu = sorted(uid.Ledger.load(B).page(1)["map"].values())[0]
    monkeypatch.setattr(uid, "_rulings_by_u", lambda book: {bu: ("宇", "human")})
    before = len(uid.Ledger.load(B).lines)
    st["sha"] = "shaA+p1"
    r = uid.advance(B, FakeStore(), booktext=_BT0)
    assert r["restored_pages"] == [] and r["reverted_pages"] == [1]
    assert r["restore_blocked"] and "裁定" in r["restore_blocked"][0]["why"][0]
    assert len(uid.Ledger.load(B).lines) == before


def test_advance_restore_blocked_when_old_number_retired_in_book_text(fb, monkeypatch):
    from guji_manager.uid import booktext as BT
    st, A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    first = dict(uid.Ledger.load(B).page(1)["map"])
    st["sha"] = "shaB+p1"
    uid.advance(B, FakeStore(), booktext=_BT0)
    st["sha"] = "shaA+p1"
    bt = BT.BookTextState(path="x", retired={min(first.values())})
    r = uid.advance(B, FakeStore(), booktext=bt, dry_run=True)
    assert r["restore_blocked"] and "u_retired" in r["restore_blocked"][0]["why"][0]


def test_advance_restore_blocked_by_open_card_or_unreadable(fb, monkeypatch):
    """换图包新号上有开着的待审卡、或读不到 pending_live：都算挡（不当作没有卡）。"""
    st, A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    st["sha"] = "shaB+p1"
    uid.advance(B, FakeStore(), booktext=_BT0)
    bus = sorted(uid.Ledger.load(B).page(1)["map"].values())
    st["sha"] = "shaA+p1"
    monkeypatch.setattr(uid, "_open_card_us", lambda book, us: {bus[0]})
    r = uid.advance(B, FakeStore(), booktext=_BT0, dry_run=True)
    assert r["restored_pages"] == [] and "待审卡" in r["restore_blocked"][0]["why"][0]

    def boom(book, us):
        raise RuntimeError("no token")
    monkeypatch.setattr(uid, "_open_card_us", boom)
    r = uid.advance(B, FakeStore(), booktext=_BT0, dry_run=True)
    assert r["restored_pages"] == [] and "读不到 pending_live" in r["restore_blocked"][0]["why"][0]


def _a_then_b(monkeypatch):
    """账：切分 A → 换图包 B，现在的切分回到 A。返回 (st, A 当初的 格号→u)。"""
    st, _A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    first = dict(uid.Ledger.load(B).page(1)["map"])
    st["sha"] = "shaB+p1"
    uid.advance(B, FakeStore(), booktext=_BT0)
    st["sha"] = "shaA+p1"
    return st, first


def _compact_and_save():
    from guji_manager.uid import compact as C
    led = uid.Ledger.load(B)
    C.compact(led)
    led.path.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in led.lines), encoding="utf-8")


def test_advance_blocks_revert_to_compacted_cut(fb, monkeypatch):
    """A 那行被 compact 掉：汇总行记着删过的切分，退回到它整页挡住，不静默发新号（CV0 12-28 复核）。"""
    st, first = _a_then_b(monkeypatch)
    _compact_and_save()
    n = len(uid.Ledger.load(B).lines)
    r = uid.advance(B, FakeStore(), booktext=_BT0)
    assert r["restore_blocked"] and "compact" in r["restore_blocked"][0]["why"][0]
    assert len(uid.Ledger.load(B).lines) == n


def test_advance_reports_unknown_when_old_compaction_kept_no_record(fb, monkeypatch):
    """旧式压缩（汇总行没记 seen）：认不出是不是退回，照发新号，但列进 compacted_unknown_pages。"""
    st, first = _a_then_b(monkeypatch)
    _compact_and_save()
    led = uid.Ledger.load(B)
    for d in led.lines:
        d.pop("seen", None)
    led.path.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in led.lines), encoding="utf-8")
    r = uid.advance(B, FakeStore(), booktext=_BT0, dry_run=True)
    assert r["restored_pages"] == [] and r["compacted_unknown_pages"] == [1]
    assert r["mass_new_pages"] == [{"page": 1, "new": 4, "cells": 4}]


def _merge_row(first, src):
    """换图那一行：旧第 2 格并进第 1 格（照 12-28 后汉书 09:9）。"""
    from guji_manager.uid.ledger import make_line
    ks = sorted(first)
    keep, gone = first[ks[0]], first[ks[1]]
    umap = {k: u for k, u in first.items() if k != ks[1]}
    uid.Ledger.load(B).append([make_line(B, 1, "shaB+p1", umap, lineage=[{"u": gone, "into": keep}], src=src)])


@pytest.mark.parametrize("src,touched,ok", [("advance", "", True), ("advance", "有新开的卡", False), ("align-page", "", False)])
def test_advance_restore_unmerges_only_pipeline_merge(fb, monkeypatch, src, touched, ok):
    st, A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    first = dict(uid.Ledger.load(B).page(1)["map"])
    _merge_row(first, src)
    monkeypatch.setattr(uid, "_touched_since", lambda book, u, ts: touched)
    r = uid.advance(B, FakeStore(), booktext=_BT0)
    if ok:
        assert r["restored_pages"] == [1] and uid.Ledger.load(B).page(1)["map"] == first
        assert not verify(uid.Ledger.load(B))
    else:
        why = "".join(r["restore_blocked"][0]["why"])
        assert r["restored_pages"] == [] and ("不能撤" in why or "被人换过号" in why)


def test_repair_rollback_page_that_already_got_new_numbers(fb, monkeypatch):
    """旧程序已给退回的页发了新号：repair_rollback 按当初那行补回；书文已在用新号的页不许补。"""
    from guji_manager.uid.ledger import make_line
    st, first = _a_then_b(monkeypatch)
    led = uid.Ledger.load(B)
    bad = {k: u + 100 for k, u in first.items()}
    led.append([make_line(B, 1, "shaA+p1", bad, lineage=[{"u": u, "new": True} for u in bad.values()]
                          + [{"u": u, "gone": True} for u in led.page(1)["map"].values()])])

    def bt(used):
        return _BTS(path="x", cells={1: [(u, None, "") for u in used]})
    lines, why = uid.repair_rollback(uid.Ledger.load(B), 1, bt(bad.values()))
    assert not lines and "换图包的新号" in why[0]
    led = uid.Ledger.load(B)
    lines, why = uid.repair_rollback(led, 1, bt(first.values()))
    assert why == [] and lines[0]["map"] == first
    led.append(lines)
    assert not verify(uid.Ledger.load(B))
    assert uid.repair_rollback(uid.Ledger.load(B), 1, bt(first.values())) == ([], [])


def test_rerun_of_same_cut_never_marks_current_number_retired(fb, monkeypatch):
    """同一切分重跑、保留现行号（kept_current）时，不能又把它记成作废。"""
    from guji_manager.uid.ledger import make_line
    st, _A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    led = uid.Ledger.load(B)
    old = dict(led.page(1)["map"])
    new = {k: u + 100 for k, u in old.items()}
    led.append([make_line(B, 1, "shaB+p1", new, boxes=led.page(1).get("boxes"),
                          lineage=[{"u": u, "new": True} for u in new.values()] + [{"u": u, "gone": True} for u in old.values()])])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: "shaB+p2")
    real = source.from_products
    monkeypatch.setattr(source, "from_products", lambda store, book, pg, with_chars=True: source.PageCut(
        pg, "shaB+p2", real(store, book, pg).cells, real(store, book, pg).boxes))
    uid.advance(B, FakeStore(), booktext=_BT0)
    assert uid.Ledger.load(B).page(1)["map"] == new and not verify(uid.Ledger.load(B))


def test_advance_restores_when_only_glyph_stamp_differs_and_under_force(fb, monkeypatch):
    """同一份切分、只是字块戳变了的退回也照当初的号还原；--force 不能绕开还原去发新号（CV0 12-28）。"""
    st, A = _revert_setup(monkeypatch)
    uid.advance(B, FakeStore(), booktext=_BT0)
    first = dict(uid.Ledger.load(B).page(1)["map"])
    st["sha"] = "shaB+p1"
    uid.advance(B, FakeStore(), booktext=_BT0)
    top = uid.Ledger.load(B).u_max()
    cut = source.from_products

    def _restamped(store, book, pg, with_chars=True):       # 现在产出的是 A 的切分、新的字块戳
        was, st["sha"] = st["sha"], "shaA+p1"
        c = cut(store, book, pg, with_chars)
        st["sha"] = was
        return source.PageCut(c.page, "shaA+p2", c.cells, c.boxes)
    monkeypatch.setattr(source, "from_products", _restamped)
    st["sha"] = "shaA+p2"
    r = uid.advance(B, FakeStore(), booktext=_BT0, force=True)
    led = uid.Ledger.load(B)
    assert r["restored_pages"] == [1] and led.page(1)["map"] == first and led.u_max() == top and not verify(led)


def test_cmd_advance_exits_3_when_a_page_is_restore_blocked(monkeypatch, capsys):
    import argparse

    from guji_manager.uid import cli
    r = {"book": B, "restore_blocked": [{"page": 7, "why": ["书文已用新号"]}]}
    monkeypatch.setattr(uid, "advance", lambda *a, **k: r)
    for name in ("_ws", "_store"):
        monkeypatch.setattr(cli, name, lambda a: None)
    ns = argparse.Namespace(book=B, pages=None, dry_run=True, force=False, shift=None, shift_revs=None, book_text=None, no_book_text=False, label=None,
                            skip_shift_suspect=False, strict_shift_pins=False, workspace=None)
    with pytest.raises(SystemExit) as e:
        cli.cmd_advance(ns)
    assert e.value.code == 3
    assert capsys.readouterr().err.strip().splitlines()[-1].endswith("还原被挡页 [7]")


def test_sync_reports_restore_blocked_and_does_not_mark_synced(fb, monkeypatch, capsys):
    """标 main／uid sync 这条路：还原被挡要带出来、不记「已对过」、不推空账、cmd_sync 退出 3（CV0 12-28）。"""
    import argparse

    from guji_manager.uid import cli, promote
    monkeypatch.setenv("GUJI_WORKSPACE", str(fb))
    uid.init_from_book_text(B, *_char_cord({1: col(1, 1, "天地")}))
    calls = []
    monkeypatch.setattr("guji_manager.datastore.packs.main_label", lambda book, *a, **k: "L1")
    monkeypatch.setattr(promote, "_db", lambda op, book, ws, env: (calls.append(op), (True, ""))[1])
    import guji_manager._cv as _cv
    monkeypatch.setattr(_cv, "ProductStore", lambda *a, **k: FakeStore())
    held = [{"page": 1, "why": ["书文这页已用换图包的新号"]}]
    monkeypatch.setattr(uid, "advance", lambda *a, **k: {"entered": 0, "u_max": 2, "via": {}, "restore_blocked": held})
    monkeypatch.setattr(uid, "mark_synced", lambda *a, **k: pytest.fail("被挡时不许记已对过"))
    monkeypatch.setattr(promote, "_retire_plan_report", lambda *a: None)
    monkeypatch.setattr("guji_manager.datastore.packs.fetch_products", lambda *a, **k: None)     # on_promote 走取包那条路
    r = promote.sync(B, "L1", str(fb), products="local", reconfirm=True)
    assert r["status"] == "blocked_restore" and r["restore_blocked"] == held and calls == ["pull"]
    promote.on_promote(B, "L1", str(fb))
    assert "还原被挡" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        cli.cmd_sync(argparse.Namespace(book=B, label="L1", workspace=str(fb), local=True, products=None, no_push=False,
                                        reconfirm=True, allow_retire=False, retire_list=None, allow_non_main=False))
    assert e.value.code == 3
    assert capsys.readouterr().err.strip().splitlines()[-1].endswith("还原被挡页 [1]")


def test_rebind_unmerge_only_named(fb):
    """账把 u2 并进 u1、书文两格都在用 → unmerge 放回原格；原格被书文没用的号占着就换回；被书文在用的号占着不动。"""
    from guji_manager.uid import rebind
    cells = [Cell(f"{B}:1:1:{i}", (1000, 100 * i, 1040, 100 * i + 50), "天") for i in (1, 2)]
    char, cord = _char_cord({1: cells})
    uid.init_from_book_text(B, char, cord)
    last = Ledger.load(B).page(1)
    k1, k2 = f"{B}:1:1:1", f"{B}:1:1:2"
    u1, u2 = last["map"][k1], last["map"][k2]
    for c_, k_ in zip(char["pages"][0]["columns"][0]["cells"], (k1, k2)):
        c_["u"] = last["map"][k_]
    Ledger.load(B).append([make_line(B, 1, last["cells_sha"], {k1: u1}, boxes={k1: last["boxes"][k1]}, chars=last.get("chars"),
                                     lineage=[{"u": u2, "into": u1}])])
    lines, rep = rebind.plan(Ledger.load(B), char, unmerge=True, cord=cord, only=set())
    assert lines == [] and [x["why"] for x in rep["不动"]] == ["不在指定名单里"]
    lines, rep = rebind.plan(Ledger.load(B), char, unmerge=True, cord=cord, only={(k2, u2)})
    assert [x["cell"] for x in rep["换回"]] == [k2] and lines


def test_rebind_unmerge_puts_merged_numbers_back(fb):
    """账把 u2 并进 u1、书文两格都在用 → unmerge 放回原格；原格被书文没用的号占着就换回；被书文在用的号占着不动。"""
    from guji_manager.uid import rebind
    cells = [Cell(f"{B}:1:1:{i}", (1000, 100 * i, 1040, 100 * i + 50), "天") for i in (1, 2)]
    char, cord = _char_cord({1: cells})
    uid.init_from_book_text(B, char, cord)
    last = Ledger.load(B).page(1)
    k1, k2 = f"{B}:1:1:1", f"{B}:1:1:2"
    u1, u2 = last["map"][k1], last["map"][k2]
    for c_, k_ in zip(char["pages"][0]["columns"][0]["cells"], (k1, k2)):
        c_["u"] = last["map"][k_]
    Ledger.load(B).append([make_line(B, 1, last["cells_sha"], {k1: u1}, boxes={k1: last["boxes"][k1]}, chars=last.get("chars"),
                                     lineage=[{"u": u2, "into": u1}])])
    assert rebind.plan(Ledger.load(B), char)[0] == []                       # 不带 unmerge 照旧不管并入的
    lines, rep = rebind.plan(Ledger.load(B), char, unmerge=True, cord=cord)
    assert [x["cell"] for x in rep["换回"]] == [k2] and lines[0]["map"] == {k1: u1, k2: u2} and lines[0]["boxes"][k2]
    led = Ledger.load(B)
    led.append(lines)
    assert verify(Ledger.load(B)) == [] and Ledger.load(B).current()[k2] == u2 and u2 not in Ledger.load(B).retired()

    led = Ledger.load(B)
    led.append([make_line(B, 1, last["cells_sha"], {k1: u1, k2: 99}, boxes=last["boxes"], chars=last.get("chars"),
                          lineage=[{"u": u2, "into": u1}, {"u": 99, "new": True}])])
    lines, rep = rebind.plan(Ledger.load(B), char, unmerge=True, cord=cord)
    assert rep["换回"][0]["账u"] == 99 and lines[0]["map"][k2] == u2 and {"u": 99, "gone": True} in lines[0]["lineage"]
    assert rebind.plan(Ledger.load(B), char, unmerge=True, cord=cord, pending_u={99: "pi_x"})[0] == []
