"""页／u 停落名单（land_stop）：默认不生效；启用后页或 u 命中就拦，名单读不出这四本整本不落；名单为空时与不启用结果一致。"""
import pytest

from guji_manager import land_stop as LS

HS, HHS, SGZ, MJ, QTW = "988g89tszv", "988g25ri0x", "988g44mdch", "99k3i35yww", "995ejelvk0"


@pytest.fixture
def lists(tmp_path, monkeypatch):
    pf, uf = tmp_path / "页.tsv", tmp_path / "u.tsv"
    pf.write_text("书\tws\t册\t页\t原因\n汉书\t988g89tszv\t1\t29\t框不符\n三国志\t988g44mdch\t02\t7\t框不符\n", encoding="utf-8")
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n后汉书\t988g25ri0x\t8\t08:120:8:7a\t25540\t于\t汙\n", encoding="utf-8")
    monkeypatch.setattr(LS, "PAGES_F", pf)
    monkeypatch.setattr(LS, "US_F", uf)
    LS._cache.clear()
    return pf, uf


def test_inactive_by_default(lists, monkeypatch):
    monkeypatch.delenv("GUJI_LAND_STOP", raising=False)
    assert LS.check(HS, "1", 29, 5) is None
    cells = {"29:1:1": "x"}
    assert LS.filter_cells(HS, "1", cells, {}) == (cells, {})


def test_page_and_u_hit(lists, monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    assert "页" in LS.check(HS, "01", 29, None)                 # 册 01 与 1 同册
    assert LS.check(HS, "1", 30, 5) is None                     # 名单外的页照常
    assert "u25540" in LS.check(HHS, "8", 3, 25540)             # u 命中，页不在名单
    assert LS.check(HHS, "8", 3, 25541) is None
    assert LS.check(SGZ, "2", 7, None) is not None
    assert LS.check(QTW, "1", 29, 25540) is None               # 不是这四本，名单不管
    assert LS.check(MJ, "1", 29, None) is None


def test_missing_or_bad_file_blocks_four_books_only(lists, monkeypatch):
    pf, _uf = lists
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    pf.write_text("书\tws\t册\t页\t原因\n汉书\t988g89tszv\t1\n", encoding="utf-8")        # 列数不够
    LS._cache.clear()
    for ws in (HS, HHS, SGZ, MJ):
        assert "一律不落" in LS.check(ws, "9", 1, 1)
    assert LS.check(QTW, "9", 1, 1) is None
    pf.unlink()
    LS._cache.clear()
    assert "缺失" in LS.check(MJ, "1", 1, 1)


def test_empty_lists_equal_inactive(tmp_path, monkeypatch):
    pf, uf = tmp_path / "p.tsv", tmp_path / "u.tsv"
    pf.write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    uf.write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n", encoding="utf-8")
    monkeypatch.setattr(LS, "PAGES_F", pf)
    monkeypatch.setattr(LS, "US_F", uf)
    cells = {"1:1:1": "甲", "2:3:4": "乙", "30:1:1": "丙"}
    u_of = {"1:1:1": 5, "2:3:4": 6, "30:1:1": 7}
    for ws in (HS, MJ, QTW):                                    # 两本受约束的书＋一本不受约束的
        monkeypatch.delenv("GUJI_LAND_STOP", raising=False)
        base = LS.filter_cells(ws, "1", cells, u_of)
        monkeypatch.setenv("GUJI_LAND_STOP", "list")
        LS._cache.clear()
        assert LS.filter_cells(ws, "1", cells, u_of) == base == (cells, {})


def test_filter_cells_uses_current_page_and_u(lists, monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    keep, held = LS.filter_cells(HS, "1", {"29:1:1": "a", "30:2:2": "b"}, {"29:1:1": 1, "30:2:2": 2})
    assert list(keep) == ["30:2:2"] and list(held) == ["29:1:1"]
    keep, held = LS.filter_cells(HHS, "8", {"3:1:1": "a", "4:1:1": "b"}, {"3:1:1": 25540, "4:1:1": 9})
    assert list(keep) == ["4:1:1"] and list(held) == ["3:1:1"]


def test_list_page_u_requires_book():
    """CV4 12-24：u 每册各自编号，list_page 只传 ws＋u 会串册，入口直接报错（不发请求）。"""
    from guji_manager.decisions_client import DecisionsClient

    class C(DecisionsClient):
        def __init__(self):
            pass

        def _call(self, *a, **k):          # 不该走到这里
            raise AssertionError("不该发请求")

    with pytest.raises(ValueError, match="必须同时给 book"):
        C().list_page("995ejelvk0", u=5)
    with pytest.raises(ValueError):
        list(C().iter("995ejelvk0", u=5))


def test_book_ws_mismatch_is_bad_list(lists, monkeypatch):
    """书名和 ws 对不上（v1 把三国志写成康熙字典的 ws）或书名不认识＝名单坏，四本一律不落。"""
    pf, _uf = lists
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    for bad in ("三国志\t988mhdsvsz\t02\t7\t框不符\n", "史記\t988g3f0wsu\t02\t7\t框不符\n"):
        pf.write_text("书\tws\t册\t页\t原因\n" + bad, encoding="utf-8")
        LS._cache.clear()
        for ws in (HS, HHS, SGZ, MJ):
            assert "对不上" in LS.check(ws, "9", 1, 1)
        assert LS.check(QTW, "9", 1, 1) is None


def test_shipped_lists_are_valid(monkeypatch):
    """仓里随带的两张表本身能读、书名与 ws 一致。"""
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    LS._cache.clear()
    pages, us, err = LS.load()
    assert err is None and pages and us
