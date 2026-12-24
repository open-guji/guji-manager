"""读不到 book-text ≠ 没有这册：不悄悄只看账发号（12-22 总管令，17 格撞号同类）。
真实册：汉书 31（988g89tszv）、后汉书 04（988g25ri0x）。"""
import json

import pytest

from guji_manager.uid import booktext as BT


def _char(u_max):
    return json.dumps({"u_max": u_max, "pages": [{"page": 1, "columns": [{"cells": [{"a": "1:1:1", "u": u_max, "c": "字"}]}]}]}).encode()


@pytest.fixture(autouse=True)
def _net(monkeypatch):
    monkeypatch.delenv("GUJI_BOOK_TEXT_RAW", raising=False)


@pytest.mark.parametrize("bid,ch", [("988g89tszv", "31"), ("988g25ri0x", "04")])
def test_main_network_failure_raises_not_none(monkeypatch, bid, ch):
    def fake(rel, timeout=30, *, base=None, strict=False):
        if strict:
            raise BT.BookTextUnreadable("net")
        return None                                   # 旧行为：网络失败又没缓存＝None，被当成「没有这章」
    monkeypatch.setattr(BT, "_fetch", fake)
    with pytest.raises(BT.BookTextUnreadable):
        BT._remote(bid, ch, "default")


@pytest.mark.parametrize("bid,ch", [("988g89tszv", "31"), ("988g25ri0x", "04")])
def test_main_missing_but_dev_has_it_uses_dev(monkeypatch, bid, ch):
    def fake(rel, timeout=30, *, base=None, strict=False):
        if rel.endswith("cord.json"):
            return None
        return _char(777) if base else None           # main 404，dev 有
    monkeypatch.setattr(BT, "_fetch", fake)
    char, _, src = BT._remote(bid, ch, "default")
    assert BT.from_char(char, None).floor() == 777 and "/dev/" in src


def test_both_missing_is_confirmed_absent(monkeypatch):
    monkeypatch.setattr(BT, "_fetch", lambda rel, timeout=30, *, base=None, strict=False: None)
    assert BT._remote("988g89tszv", "31", "default") is None


def test_load_raw_swallowed_exception_now_raises(monkeypatch):
    import guji_manager.online_lists as OL
    monkeypatch.setattr(OL, "ident", lambda *a, **k: (_ for _ in ()).throw(ValueError("坏了")))
    with pytest.raises(BT.BookTextUnreadable):
        BT.load_raw("04", "ws")


def test_issue_floor_takes_max_of_ledger_and_booktext():
    class L:
        def u_max(self):
            return 100

    class B:
        def floor(self):
            return 250
    assert BT.issue_floor(L(), B()) == 250
    assert BT.issue_floor(L(), None) == 100

    class B2:
        def floor(self):
            return 50
    assert BT.issue_floor(L(), B2()) == 100


def test_ledger_u_max_missing_ledger_is_zero(monkeypatch):
    import guji_manager.uid.ledger as LG
    monkeypatch.setattr(LG.Ledger, "load", classmethod(lambda cls, *a, **k: (_ for _ in ()).throw(RuntimeError("no"))))
    assert BT.ledger_u_max("04") == 0


def test_advance_stops_when_booktext_unreadable(monkeypatch):
    import guji_manager.uid as U
    import guji_manager.uid.ledger as LG

    class Led:
        exists = True
        lines: list = []

        def u_max(self):
            return 5
    monkeypatch.setattr(LG.Ledger, "load", classmethod(lambda cls, *a, **k: Led()))
    monkeypatch.setattr(U, "canon_book", lambda b, r=None: b)
    monkeypatch.setattr(BT, "load", lambda *a, **k: (_ for _ in ()).throw(BT.BookTextUnreadable("net")))
    with pytest.raises(SystemExit) as e:
        U.advance("04", None, [1], dry_run=True)
    assert "net" in str(e.value)


def test_u_handoff_u_max_not_below_ledger(monkeypatch):
    import guji_manager.uid.booktext as UB
    from guji_manager.swap import booktext as SB

    def mk():
        return {"u_max": 10, "pages": [{"page": 1, "columns": [{"cells": [{"a": "1:1:1", "u": 10, "c": "字"}]}]}], "u_retired": []}
    monkeypatch.setattr(UB, "ledger_u_max", lambda book, root=None: 99)
    old, new = mk(), mk()
    why, _ = SB.u_handoff(old, new, "04")
    assert why is None and new["u_max"] == 99
    new2 = mk()
    monkeypatch.setattr(UB, "ledger_u_max", lambda book, root=None: 0)
    SB.u_handoff(mk(), new2, "04")
    assert new2["u_max"] == 10


def test_gone_with_text_gate(tmp_path, monkeypatch):
    """退役 u 在书文里挂着字就拒推；逐格写理由的清单才放行；占位字不算挂字（GM2 12-24 三史错号）。"""
    import pytest
    from guji_manager.uid import booktext as BT
    bt = BT.BookTextState(path="x", u_max=9, retired=set(),
                          cells={1: [(1, None, "一"), (2, None, "□"), (3, None, "三")]})
    monkeypatch.delenv("GUJI_UID_GONE_LIST", raising=False)
    assert BT.check_gone_with_text("14", [2], bt) == []
    with pytest.raises(BT.GoneWithText):
        BT.check_gone_with_text("14", [1, 2, 3], bt)
    assert [u for u, _, _ in BT.check_gone_with_text("14", [1, 3], bt, dry_run=True)] == [1, 3]
    lst = tmp_path / "ok.tsv"
    lst.write_text("u\t理由\n1\t确认是墨渍\n3\t\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_UID_GONE_LIST", str(lst))
    with pytest.raises(BT.GoneWithText):
        BT.check_gone_with_text("14", [1, 3], bt)          # 3 没写理由
    assert BT.check_gone_with_text("14", [1], bt) == []
