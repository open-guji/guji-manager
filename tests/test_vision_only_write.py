"""刻形／两路盲看通道：只靠看图不放（用户 12-24 13:44 PST，GUJI-878）；有 basis_class 看图以外依据才放。"""
from guji_manager import waive as _waive
import pytest
from guji_manager.release_write_guard import vision_only_write_problem as f


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    _waive.revoke(monkeypatch, "vision_only_write_ok")


def test_vision_only_blocked():
    assert "不算放行依据" in f({"basis": "carved_form", "shape": "堕"})
    assert f({"basis": "blind2", "shape": "堕", "basis_class": "看图"})        # 不在六类里


def test_backed_passes():
    assert f({"basis": "carved_form", "shape": "堕", "basis_class": "整理本同字", "ref": "堕"}) is None
    assert f({"basis": "carved_form", "shape": "堕", "basis_class": "文意"}) is None


def test_ref_same_needs_same_char():
    assert f({"basis": "blind2", "shape": "堕", "basis_class": "整理本同字", "ref": "墮"})


def test_env_override(monkeypatch):
    _waive.grant(monkeypatch, "vision_only_write_ok")
    assert f({"basis": "carved_form", "shape": "堕"}) is None


def test_check_event_carved_blocked_without_basis():
    from guji_manager.release_write_guard import check_event
    from types import SimpleNamespace as N
    e = N(payload={"level": "ai", "v": "confirm", "basis": "carved_form", "shape": "堕"}, target=N(key="02:1:1:1", book="02", anchor={}))
    assert "不算放行依据" in check_event(e, norm={}, hold=lambda *a: None)
