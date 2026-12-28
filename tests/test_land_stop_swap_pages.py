"""换图页 u 绑错闸（CV0 12-25 1059/1063）：停落名单的页行对按 u 补依据、关卡、收单都拦；名单坏就整书停。"""
import pytest
from guji_manager import land_stop as LS


@pytest.fixture
def lst(tmp_path, monkeypatch):
    d = tmp_path / "ai_hold"; d.mkdir()
    (d / "停落名单-页.tsv").write_text("书\tws\t册\t页\t原因\n后汉书\t988g25ri0x\t08\t120\t换图页\n", encoding="utf-8")
    (d / "停落名单-u.tsv").write_text("书\tws\t册\t书文格\tu\t原因\n", encoding="utf-8")
    monkeypatch.setattr(LS, "PAGES_F", d / "停落名单-页.tsv"); monkeypatch.setattr(LS, "US_F", d / "停落名单-u.tsv")
    monkeypatch.setenv("GUJI_LAND_STOP", "list"); LS._cache.clear()
    return d


def test_page_on_list_blocked_other_pages_free(lst):
    assert LS.check_by_u("988g25ri0x", "8", 5, addr="120:4:18")
    assert LS.check_by_u("988g25ri0x", "08", 5, addr="120:4:18")
    assert LS.check_by_u("988g25ri0x", "8", 5, addr="121:4:18") is None
    assert LS.check_by_u("988g44mdch", "8", 5, addr="120:4:18") is None      # 别的书不受影响


def test_addr_unresolved_on_listed_volume_blocks(lst):
    assert "对不上" in LS.check_by_u("988g25ri0x", "8", 5, addr="")
    assert LS.check_by_u("988g25ri0x", "9", 5, addr="") is None            # 没登记的册不管


def test_broken_list_stops_registered_books(lst):
    (lst / "停落名单-页.tsv").write_text("书\tws\t册\t页\t原因\n后汉书\t988g25ri0x\t08\n", encoding="utf-8")
    LS._cache.clear()
    assert LS.check_by_u("988mhdsvsz", "3", 1, addr="1:1:1")              # 康熙也登记在 BOOKS 里：名单坏＝停
    assert "停落名单读不出" in LS.check_by_u("not-a-registered-ws", "3", 1, addr="1:1:1")      # 12-28：没登记的书读不出名单也停


def test_basis_supplement_rejects_listed_page(lst, monkeypatch):
    from guji_manager import basis_supplement as B, land_stop
    monkeypatch.setattr(land_stop, "check_by_u", lambda ws, vol, u, addr=None: "在停落名单-页.tsv（册8 页120）")
    class C: ws = "988g25ri0x"
    monkeypatch.setattr(B, "_ws_of", lambda ctx: "988g25ri0x")
    row = {"册": "08", "u": "5", "AI字": "甲", "basis_class": "整理本同字", "说明": "x", "出处": "y"}
    out = B.check_row(row, [], C(), "2026-12-25T00:00:00Z")
    assert out[0] == "拒收" and "停落名单" in out[1]


def test_swap_load_ai_hold_skips_listed_page(lst, monkeypatch):
    """换包按 u 套用裁定：名单页上的格不带字，名单外照旧；名单读不出就停。"""
    from guji_manager.swap import booktext as B
    old = {"pages": [{"columns": [{"cells": [{"a": "120:1:1", "c": "甲", "u": 1}, {"a": "121:1:1", "c": "乙", "u": 2}]}]}]}

    class DC:
        def rows_page(self, ws, since_seq=0, level=None, book=None):
            if level != "human" or since_seq:
                return [], 0, False
            rows = [{"unit": "cell", "kind": "confirm", "u": 1, "value": "丙", "ts": "1", "cell_key": "08:120:1:1", "book": "08", "level": "human", "actor": "user"},
                    {"unit": "cell", "kind": "confirm", "u": 2, "value": "丁", "ts": "1", "cell_key": "08:121:1:1", "book": "08", "level": "human", "actor": "user"}]
            return rows, 1, False
    got = B.load_ai_hold("988g25ri0x", "08", old, client=DC())
    assert got == {"121:1:1": "丁"}
    (lst / "停落名单-页.tsv").write_text("书\tws\t册\t页\t原因\n后汉书\t988g25ri0x\t08\n", encoding="utf-8")
    LS._cache.clear()
    with pytest.raises(SystemExit):
        B.load_ai_hold("988g25ri0x", "08", old, client=DC())


def test_settle_sync_does_not_close_cards_on_listed_pages(lst, monkeypatch, tmp_path):
    from guji_manager.review import settle_sync as SS
    from guji_manager import land_stop
    assert land_stop.check("988g25ri0x", "8", 120, 5)        # 名单页
    assert land_stop.check("988g25ri0x", "8", 121, 5) is None


def test_fix_list_skips_listed_page(lst, tmp_path):
    from guji_manager.swap import booktext as B
    old = {"pages": [{"columns": [{"cells": [{"a": "120:1:1", "c": "甲", "u": 1}, {"a": "121:1:1", "c": "乙", "u": 2}]}]}]}
    f = tmp_path / "fix.tsv"
    f.write_text("书\t册\tu\t现字\t新字\t依据\n后汉书\t8\t1\t甲\t丙\t依据A\n后汉书\t8\t2\t乙\t丁\t依据B\n", encoding="utf-8")
    ok, notes, errs = B.load_fix_list(str(f), "后汉书", 8, old, ws_id="988g25ri0x")
    assert ok == {"121:1:1": ("乙", "丁")} and not errs and any("停落名单" in n for n in notes)
    assert B.load_fix_list(str(f), "后汉书", 8, old)[0].keys() == {"120:1:1", "121:1:1"}      # 不给 ws_id＝旧行为
