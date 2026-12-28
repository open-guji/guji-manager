from guji_manager import land_stop as L


def test_song_shu_registered():
    assert L.BOOKS.get("宋书") == "988g14m9dw"


def test_unregistered_ws_listed(monkeypatch):
    monkeypatch.setattr(L, "load", lambda: ({("988g14m9dw", "1", 3), ("zzzzzzzzzz", "1", 3)}, {("yyyyyyyyyy", "2", 9)}, None))
    assert L.unregistered_ws() == ["yyyyyyyyyy", "zzzzzzzzzz"]


def test_real_lists_have_no_unregistered_ws(monkeypatch):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    monkeypatch.delenv("GUJI_LAND_STOP_DIR", raising=False)
    monkeypatch.setattr(L, "_cache", {})
    assert L.unregistered_ws() == []
