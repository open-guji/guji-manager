import json

from guji_manager.recompute import loop


def test_released_v01_skips_and_env_off(monkeypatch):
    idx = json.dumps({"chapters": [{"file": "027", "text_version": "0.1.18"}, {"file": "028", "text_version": "0.0.9"}]}).encode()
    monkeypatch.setattr("guji_manager.uid.booktext._fetch", lambda rel, *a, **k: idx)
    loop._V01_CACHE.clear()
    assert "已出 v0.1" in loop.released_v01("995ejelvk0", "027")
    assert loop.released_v01("995ejelvk0", "028") is None
    assert loop.released_v01("995ejelvk0", "999") is None
    monkeypatch.setenv("GUJI_RECOMPUTE_SKIP_V01", "0")
    assert loop.released_v01("995ejelvk0", "027") is None
    loop._V01_CACHE.clear()


def test_released_v01_unreadable_raises(monkeypatch):
    import pytest

    from guji_manager.uid.booktext import BookTextUnreadable

    def boom(*a, **k):
        raise BookTextUnreadable("net")
    monkeypatch.setattr("guji_manager.uid.booktext._fetch", boom)
    loop._V01_CACHE.clear()
    with pytest.raises(BookTextUnreadable):
        loop.released_v01("995ejelvk0", "027")
    assert "995ejelvk0" not in loop._V01_CACHE      # 失败不缓存，下趟重试


def test_released_v01_404_means_no_chapters(monkeypatch):
    monkeypatch.setattr("guji_manager.uid.booktext._fetch", lambda *a, **k: None)
    loop._V01_CACHE.clear()
    assert loop.released_v01("995ejelvk0", "027") is None
    loop._V01_CACHE.clear()
