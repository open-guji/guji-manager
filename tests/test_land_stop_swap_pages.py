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
    assert LS.check_by_u("not-a-registered-ws", "3", 1, addr="1:1:1") is None


def test_basis_supplement_rejects_listed_page(lst, monkeypatch):
    from guji_manager import basis_supplement as B, land_stop
    monkeypatch.setattr(land_stop, "check_by_u", lambda ws, vol, u, addr=None: "在停落名单-页.tsv（册8 页120）")
    class C: ws = "988g25ri0x"
    monkeypatch.setattr(B, "_ws_of", lambda ctx: "988g25ri0x")
    row = {"册": "08", "u": "5", "AI字": "甲", "basis_class": "整理本同字", "说明": "x", "出处": "y"}
    out = B.check_row(row, [], C(), "2026-12-25T00:00:00Z")
    assert out[0] == "拒收" and "停落名单" in out[1]
