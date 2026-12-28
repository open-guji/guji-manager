"""导出最后一道护书文真字（史記 38 册 113:6:8 u26833、51:3:21a u11161、49:1:8 u10523 瀄）。"""
from guji_manager.output.keep_prev_real import keep_prev_real


def _doc(cells):
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}


PREV = _doc([{"a": "113:6:8", "u": 26833, "c": "甲"}, {"a": "51:3:21a", "u": 11161, "c": "乙"}, {"a": "49:1:8", "u": 10523, "c": "瀄"},
             {"a": "9:9:9", "u": 1, "c": "丙"}, {"a": "9:9:8", "u": 2, "c": "□"}])


def _new():
    return _doc([{"a": "113:6:8", "u": 26833, "c": "□"}, {"a": "51:3:21a", "u": 11161, "c": "□", "fig": "f1"},
                 {"a": "49:1:8", "u": 10523, "c": "□"}, {"a": "9:9:9", "u": 1, "c": "丙"}, {"a": "9:9:8", "u": 2, "c": "□"}])


def test_three_cells_kept():
    n = _new()
    fig = {"figures": [{"id": "f1"}]}
    got = keep_prev_real(n, PREV, fig_doc=fig)
    assert {x["u"] for x in got} == {26833, 11161, 10523}
    cs = {c["a"]: c for c in n["pages"][0]["columns"][0]["cells"]}
    assert cs["113:6:8"]["c"] == "甲" and cs["49:1:8"]["c"] == "瀄" and cs["51:3:21a"]["c"] == "乙" and "fig" not in cs["51:3:21a"]
    assert fig["figures"] == []
    assert cs["9:9:8"]["c"] == "□"                      # 书文本来就是 □，不动


def test_allowed_cells_and_us_exempt():
    n = _new()
    got = keep_prev_real(n, PREV, allowed_cells={"51:3:21a"}, allowed_us={10523})
    assert {x["u"] for x in got} == {26833}
    cs = {c["a"]: c for c in n["pages"][0]["columns"][0]["cells"]}
    assert cs["51:3:21a"]["c"] == "□" and cs["49:1:8"]["c"] == "□"


def test_first_issue_no_prev_and_pua_kept():
    assert keep_prev_real(_new(), None) == []
    prev = _doc([{"a": "7:1:1", "u": 12862, "c": "\U0010C000"}])
    n = _doc([{"a": "7:1:1", "u": 12862, "c": "□"}])
    assert keep_prev_real(n, prev)[0]["old"] == "\U0010C000"


def test_described_cell_reported_via_returned_list():
    n = _doc([{"a": "51:3:21a", "u": 11161, "c": "□", "unk": "x"}])
    got = keep_prev_real(n, PREV)
    assert got and got[0]["a"] == "51:3:21a" and got[0]["new"] == "□[认不出]"


def test_structural_desc():
    from guji_manager.output.keep_prev_real import is_structural_desc as f
    assert f("⿰氵本") and f("左边是水旁")
    assert not f("殆知阁缺字，待识") and not f("无法识别")


def test_end_to_end_char_json_has_book_text_char():
    """槽位无字（包里 □）＋书文真字：走 from_pages_json 出的 char.json，护字后就是书文字，没有 unk／fig。"""
    from guji_manager.formats import guji_char_cord as cc

    def pj(c):
        cells = [{"a": "33:4:4a", "o": 0, "c": "甲", "box": [0, 0, 10, 10]}, {"a": "33:4:4b", "o": 1, "c": c, "box": [0, 12, 10, 10]}]
        return {"book": {"id": "b"}, "volume": 5, "n_chars": 2,
                "pages": [{"page": 33, "canvas": {"id": "c33", "width": 100, "height": 100}, "image": {"width": 100, "height": 100},
                           "columns": [{"n": 4, "runs": [{"o": [0, 2], "lane": "main"}]}], "cells": cells}]}
    uids = {"map": {"33:4:4a": 1, "33:4:4b": 2}, "u_max": 2, "u_retired": []}
    prev = cc.from_pages_json(pj("瀄"), uids=uids, chapter="005")[0]["005.char.json"]
    new = cc.from_pages_json(pj("□"), uids=uids, chapter="005")[0]["005.char.json"]
    assert keep_prev_real(new, prev)
    cell = [c for col in new["pages"][0]["columns"] for c in col["cells"] if c["a"] == "33:4:4b"][0]
    assert cell["c"] == "瀄" and "unk" not in cell and "fig" not in cell


def test_u_address_mismatch_not_written():
    prev = _doc([{"a": "5:1:1", "u": 7, "c": "甲"}])
    n = _doc([{"a": "5:1:2", "u": 7, "c": "□"}])
    mm = []
    assert keep_prev_real(n, prev, mismatch_out=mm) == []
    assert mm[0]["prev_a"] == "5:1:1" and n["pages"][0]["columns"][0]["cells"][0]["c"] == "□"


def test_gm4_shifted_cut_counterexample():
    """切位改过：u500 原在 25:3:4（甲），新包里跑到 25:3:5（□），那里原是 u501（乙）：不能把甲写到 25:3:5。"""
    prev = _doc([{"a": "25:3:4", "u": 500, "c": "甲"}, {"a": "25:3:5", "u": 501, "c": "乙"}])
    n = _doc([{"a": "25:3:4", "u": 501, "c": "乙"}, {"a": "25:3:5", "u": 500, "c": "□"}])
    mm = []
    assert keep_prev_real(n, prev, mismatch_out=mm) == []
    cs = n["pages"][0]["columns"][0]["cells"]
    assert [c["c"] for c in cs] == ["乙", "□"]
    assert mm == [{"a": "25:3:5", "u": 500, "prev_a": "25:3:4", "old": "甲"}]


def test_prev_without_u_and_pack_with_u_not_written():
    prev = _doc([{"a": "25:3:4", "c": "甲"}])
    n = _doc([{"a": "25:3:4", "u": 500, "c": "□"}])
    nu = []
    assert keep_prev_real(n, prev, no_u_out=nu) == []
    assert nu == [{"a": "25:3:4", "u": 500, "old": "甲"}] and n["pages"][0]["columns"][0]["cells"][0]["c"] == "□"


def test_blank_ok_key_is_book_vol_u(monkeypatch, tmp_path):
    from tests import blank_table_helper as BT
    BT.make(monkeypatch, tmp_path, [("史記", "38", 26833, "生效"), ("史記", "37", 99, "生效")])
    from guji_manager.output.keep_prev_real import blank_ok_us
    r = "史記:38:26833=看过图;史記:37:99=别册;10523=只写u不放行"
    assert blank_ok_us("史記", "038", r) == {26833}
    assert blank_ok_us("史記", "37", r) == {99}
    assert blank_ok_us("脉经", "38", r) == set()


def test_blank_ok_accepts_ws_or_book_set(monkeypatch, tmp_path):
    from tests import blank_table_helper as BT
    BT.make(monkeypatch, tmp_path, [("988g3f0wsu", "38", 5, "生效")])
    from guji_manager.output.keep_prev_real import blank_ok_us
    assert blank_ok_us({"史記", "988g3f0wsu"}, "038", "988g3f0wsu:38:5=ok") == {5}


def _chdoc():
    return {"u_max": 3, "pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "113:6:8", "u": 26833, "c": "□"}, {"a": "9:9:9", "u": 1, "c": "丙"}]}]}]}


def test_step_first_release_untouched(tmp_path, capsys):
    from guji_manager.output.keep_prev_real import keep_real_step
    new = {"005.char.json": _chdoc()}
    kept, bad = keep_real_step("史記", "005", new, None, {}, [], [], str(tmp_path))
    assert kept is None and bad == 0 and new["005.char.json"]["pages"][0]["columns"][0]["cells"][0]["c"] == "□"
    assert not (tmp_path / "005.keep_real.tsv").exists()


def test_step_keeps_and_writes_report(tmp_path):
    from guji_manager.output.keep_prev_real import keep_real_step
    prev = _doc([{"a": "113:6:8", "u": 26833, "c": "甲"}, {"a": "9:9:9", "u": 1, "c": "丙"}])
    new = {"005.char.json": _chdoc()}
    kept, bad = keep_real_step("史記", "005", new, prev, {"史記:113:6:8": "⿰氵本"}, ["史記:113:6:8"], [], str(tmp_path))
    assert bad == 0 and kept is not None
    assert new["005.char.json"]["pages"][0]["columns"][0]["cells"][0]["c"] == "甲"
    tsv = (tmp_path / "005.keep_real.tsv").read_text(encoding="utf-8")
    assert "113:6:8" in tsv and "⿰氵本" in tsv


def test_step_readback_flags_lost(tmp_path):
    from guji_manager.output.keep_prev_real import keep_real_step
    prev = _doc([{"a": "9:9:9", "u": 1, "c": "丙"}])
    new = {"005.char.json": _chdoc()}
    _, bad = keep_real_step("史記", "005", new, prev, {}, [], ["史記:113:6:8"], str(tmp_path))
    assert bad == 1            # 排除名单说放开，最终却是 □：回读核实算失败


def test_step_allowed_blank_by_ws_vol_u(tmp_path, monkeypatch):
    from guji_manager import waive
    from guji_manager.output.keep_prev_real import keep_real_step
    from tests import blank_table_helper as BT
    BT.make(monkeypatch, tmp_path, [("史記", "005", 26833, "生效")])
    waive.grant(monkeypatch, "swap_blank_ok", "史記:005:26833=看过图确认无字")
    prev = _doc([{"a": "113:6:8", "u": 26833, "c": "甲"}])
    new = {"005.char.json": _chdoc()}
    keep_real_step("史記", "005", new, prev, {}, [], [], str(tmp_path))
    assert new["005.char.json"]["pages"][0]["columns"][0]["cells"][0]["c"] == "□"


def test_prev_real_char_with_unk_mark_is_protected():
    """史記 02 197:6:5b u49392 𨸔：书文现格是「真字＋unk 无法识别」，新结果导成 □＋fig；护字要认出它并写回（不再静默跳过）。"""
    prev = _doc([{"a": "197:6:5b", "u": 49392, "c": "𨸔", "unk": "无法识别"}])
    n = _doc([{"a": "197:6:5b", "u": 49392, "c": "□", "fig": "f1"}])
    fig = {"figures": [{"id": "f1"}]}
    got = keep_prev_real(n, prev, fig_doc=fig)
    cell = n["pages"][0]["columns"][0]["cells"][0]
    assert got and cell["c"] == "𨸔" and "fig" not in cell and "unk" not in cell and fig["figures"] == []      # schema：带 unk 的格 c 必须是 □，所以只留真字
    assert got[0]["unk_dropped"] == "无法识别"


def test_new_real_char_with_unk_drops_unk_and_records():
    prev = _doc([{"a": "1:1:1", "u": 5, "c": "甲", "unk": "无法识别"}])
    n = _doc([{"a": "1:1:1", "u": 5, "c": "乙", "unk": "无法识别"}])
    got = keep_prev_real(n, prev)
    cell = n["pages"][0]["columns"][0]["cells"][0]
    assert cell == {"a": "1:1:1", "u": 5, "c": "乙"} and got[0]["unk_dropped"] == "无法识别" and got[0]["new"] == "乙"


def test_readback_ignores_cells_whose_book_text_is_blank(tmp_path):
    """用户判认不出、书文本来就是 □ 的格（史記 02 02:83:4:7 u22176、02:166:8:12 u42425）被列进「放开」名单也不该算没留住；书文里找不到的格仍核。"""
    from guji_manager.output.keep_prev_real import keep_real_step
    prev = _doc([{"a": "83:4:7", "u": 22176, "c": "□"}, {"a": "166:8:12", "u": 42425, "c": "□"}, {"a": "9:9:9", "u": 1, "c": "丙"}])
    new = {"005.char.json": _doc([{"a": "83:4:7", "u": 22176, "c": "□"}, {"a": "166:8:12", "u": 42425, "c": "□", "unk": "无法识别"}, {"a": "9:9:9", "u": 1, "c": "丙"}])}
    _, bad = keep_real_step("02", "005", new, prev, {}, [], ["02:83:4:7", "02:166:8:12"], str(tmp_path))
    assert bad == 0
    new2 = {"005.char.json": _doc([{"a": "70:1:1", "u": 9, "c": "□"}])}
    _, bad2 = keep_real_step("02", "005", new2, prev, {}, [], ["02:70:1:1"], str(tmp_path))
    assert bad2 == 1          # 书文里找不到这格：读不到不放过


def test_readback_finds_book_text_cell_by_u_when_cut_moved(tmp_path):
    """切位变过：旧格号 5:1:1 上恰好是 □，但同 u 的书文字现在在 5:1:2 是真字——按 u 找，要核（没留住就失败）；按格号会误当「书文本来 □」放过。"""
    from guji_manager.output.keep_prev_real import keep_real_step
    prev = _doc([{"a": "5:1:1", "u": 99, "c": "□"}, {"a": "5:1:2", "u": 7, "c": "甲"}])
    new = {"005.char.json": _doc([{"a": "5:1:1", "u": 7, "c": "□"}])}      # 新包 u7 搬到了 5:1:1，导成 □
    _, bad = keep_real_step("02", "005", new, prev, {}, [], ["02:5:1:1"], str(tmp_path))
    assert bad == 2      # u7 在书文是真字「甲」→ 要留住：u 与格号不一致（不写）算 1，回读核出没留住算 1
    new2 = {"005.char.json": _doc([{"a": "5:1:1", "u": 99, "c": "□"}])}   # u99 书文本来 □：不用留
    _, bad2 = keep_real_step("02", "005", new2, prev, {}, [], ["02:5:1:1"], str(tmp_path))
    assert bad2 == 0


def _shifted():
    """u500 书文在 25:3:4（甲），新包里在 25:3:5（□）。"""
    prev = {"pages": [{"columns": [{"cells": [{"a": "25:3:4", "u": 500, "c": "甲"}]}]}]}
    new = {"005.char.json": {"pages": [{"columns": [{"cells": [{"a": "25:3:5", "u": 500, "c": "□"}]}]}]}}
    return prev, new


def test_step_mismatch_outside_only_pages_warns_only(tmp_path, capsys):
    from guji_manager.output.keep_prev_real import keep_real_step
    prev, new = _shifted()
    _, bad = keep_real_step("史記", "005", new, prev, {}, [], [], str(tmp_path), scope={198: None})
    assert bad == 0 and "范围（--only-pages）外还有对不上的 1 格" in capsys.readouterr().out
    assert "范围外·u与格号不一致" in (tmp_path / "005.keep_real.tsv").read_text(encoding="utf-8")
    for scope in ({25: None}, {25: {3}}, None):                   # 范围内（整页、这一列、没给范围）照拦
        prev, new = _shifted()
        assert keep_real_step("史記", "005", new, prev, {}, [], [], str(tmp_path), scope=scope)[1] == 1, scope


def test_step_ledger_proven_move_keeps_char_at_new_cell(tmp_path):
    """账已对齐、书文待换：按 u 把书文字写到新格号，不挡；账证明不了的照拦。"""
    from guji_manager.output.keep_prev_real import keep_real_step
    prev, new = _shifted()
    _, bad = keep_real_step("史記", "005", new, prev, {}, [], [], str(tmp_path), scope={25: None},
                            moved_ok=lambda u, a, p: (u, a, p) == (500, "25:3:5", "25:3:4"))
    assert bad == 0 and new["005.char.json"]["pages"][0]["columns"][0]["cells"][0]["c"] == "甲"
    prev, new = _shifted()
    assert keep_real_step("史記", "005", new, prev, {}, [], [], str(tmp_path), moved_ok=lambda *a: False)[1] == 1
    assert new["005.char.json"]["pages"][0]["columns"][0]["cells"][0]["c"] == "□"


def test_moved_checker_needs_ledger_history(monkeypatch):
    from guji_manager import u_stamp
    from guji_manager.uid.ledger import Ledger, make_line
    led = Ledger("vol01", None, [make_line("vol01", 25, "a" * 8, {"vol01:25:3:4": 500}, src="advance"),
                                 make_line("vol01", 25, "b" * 8, {"vol01:25:3:5": 500}, src="advance")])
    monkeypatch.setattr(u_stamp, "_ledger", lambda b: led)
    ok = u_stamp.moved_checker("vol01")
    assert ok(500, "25:3:5", "25:3:4")
    assert not ok(500, "25:3:5", "25:3:3") and not ok(500, "25:3:4", "25:3:5") and not ok(501, "25:3:5", "25:3:4")
