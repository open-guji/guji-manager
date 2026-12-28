import pytest

from guji_manager.uid import booktext as BT


def test_absent_confirmed_returns_none_true(monkeypatch):
    monkeypatch.setattr(BT, "load_raw", lambda *a, **k: None)
    monkeypatch.setattr(BT, "_remote", lambda bid, ch, ed: None)
    import guji_manager.online_lists as OL
    monkeypatch.setattr(OL, "ident", lambda book, ws=None: ("bk", "041"))
    assert BT.load_raw_or_absent("41") == (None, True)


def test_local_missing_but_remote_has_it_is_used(monkeypatch):
    monkeypatch.setattr(BT, "load_raw", lambda *a, **k: None)
    got = ({"pages": []}, None, "remote")
    monkeypatch.setattr(BT, "_remote", lambda bid, ch, ed: got)
    import guji_manager.online_lists as OL
    monkeypatch.setattr(OL, "ident", lambda book, ws=None: ("bk", "041"))
    assert BT.load_raw_or_absent("41", repo="/x") == (got, False)


def test_unclear_stays_stopped(monkeypatch):
    monkeypatch.setattr(BT, "load_raw", lambda *a, **k: None)
    import guji_manager.online_lists as OL
    monkeypatch.setattr(OL, "ident", lambda book, ws=None: (None, None))
    with pytest.raises(BT.BookTextUnreadable):
        BT.load_raw_or_absent("41")

    def boom(bid, ch, ed):
        raise BT.BookTextUnreadable("网络")
    monkeypatch.setattr(OL, "ident", lambda book, ws=None: ("bk", "041"))
    monkeypatch.setattr(BT, "_remote", boom)
    with pytest.raises(BT.BookTextUnreadable):
        BT.load_raw_or_absent("41")
