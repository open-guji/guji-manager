import json

from guji_manager.recompute import loop
from guji_manager import waive as _waive


def test_released_v01_skips_and_env_off(monkeypatch):
    idx = json.dumps({"chapters": [{"file": "027", "text_version": "0.1.18"}, {"file": "028", "text_version": "0.0.9"}]}).encode()
    monkeypatch.setattr("guji_manager.uid.booktext._fetch", lambda rel, *a, **k: idx)
    loop._V01_CACHE.clear()
    assert "已出 v0.1" in loop.released_v01("995ejelvk0", "027")
    assert loop.released_v01("995ejelvk0", "028") is None
    assert loop.released_v01("995ejelvk0", "999") is None
    _waive.test_off(monkeypatch, "GUJI_RECOMPUTE_SKIP_V01")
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


def test_released_v01_matches_any_volume_width(monkeypatch):
    """殿本／史記章文件名两位（'01'）、脉经一位、全唐文三位：旧写法只试三位，非全唐文的书一律没拦住（12-23）。"""
    for names, asks in ((["01", "02"], ["01", "1", "001"]), (["1", "2"], ["1", "01", "001"]), (["001", "002"], ["1", "01", "001"])):
        idx = json.dumps({"chapters": [{"file": names[0], "text_version": "1.5.35"}, {"file": names[1], "text_version": "0.0.9"}]}).encode()
        monkeypatch.setattr("guji_manager.uid.booktext._fetch", lambda rel, *a, **k: idx)
        loop._V01_CACHE.clear()
        for a in asks:
            assert "已出 v0.1" in loop.released_v01("96mid1ogzk", a), (names, a)
        assert loop.released_v01("96mid1ogzk", "2") is None
    loop._V01_CACHE.clear()
