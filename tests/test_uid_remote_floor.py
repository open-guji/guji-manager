"""发号前对齐远程书文：本机仓缺章、落后时不许只看账／本机发号（史記表格格的号只在书文里，12-28）。"""
import pytest

from guji_manager.uid import booktext as BT


def _st(u_max, path, dev_floor=0):
    return BT.BookTextState(path=path, u_max=u_max, dev_floor=dev_floor, retired=set())


def test_local_floor_raised_by_remote(monkeypatch):
    monkeypatch.setattr(BT, "remote_state", lambda *a, **kw: _st(25046, "https://x"))
    bt = BT.with_remote("09", _st(7913, "/repo/09.char.json"))
    assert bt.floor() == 25046


def test_local_missing_uses_remote(monkeypatch):
    remote = _st(500, "https://x")
    monkeypatch.setattr(BT, "remote_state", lambda *a, **kw: remote)
    assert BT.with_remote("09", None) is remote


def test_remote_or_handmade_state_not_refetched(monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("不该再取远程")
    monkeypatch.setattr(BT, "remote_state", boom)
    for path in ("https://x", ""):
        assert BT.with_remote("09", _st(3, path)).floor() == 3


def test_unreadable_stops(monkeypatch):
    def down(*a, **kw):
        raise BT.BookTextUnreadable("网络失败")
    monkeypatch.setattr(BT, "remote_state", down)
    with pytest.raises(BT.BookTextUnreadable):
        BT.with_remote("09", _st(3, "/repo/09.char.json"))
