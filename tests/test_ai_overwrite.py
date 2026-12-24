"""AI 不改书文已有字（CV0 12-24 21:17Z／21:20Z）。"""
import pytest

from guji_manager import ai_hold as H


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(H, "registered_variant", lambda a, b: frozenset((a, b)) == frozenset("搖摇"))


def test_blank_and_same_pass():
    assert H.ai_overwrite_hold("□", "子", "wenyi") is None          # 补字
    assert H.ai_overwrite_hold("", "子", "wenyi") is None
    assert H.ai_overwrite_hold("甲", "甲", "wenyi") is None
    assert H.ai_overwrite_hold("甲", "乙", "wenyi", same=lambda a, b: True) is None   # 码位归一后同字


def test_wenyi_keeps_existing_char_except_ji_yi_si():
    assert "留现字" in H.ai_overwrite_hold("木", "本", "wenyi")
    assert "留现字" in H.ai_overwrite_hold("日", "曰", "wenyi_majority")     # 日曰不放开
    assert "留现字" in H.ai_overwrite_hold("太", "大", "")                    # 老批没记 basis 按文意
    for a, b in (("己", "已"), ("已", "巳"), ("巳", "己")):
        assert H.ai_overwrite_hold(a, b, "wenyi") is None                      # 己已巳放开
    assert "留现字" in H.ai_overwrite_hold("己", "子", "wenyi")               # 只放组内互改


def test_vision_channels_pass_for_different_meaning_but_not_registered_variants():
    for b in ("vision", "carved_form", "blind2", "jiazhu_song"):
        assert H.ai_overwrite_hold("木", "本", b) is None
        assert "同义异体" in H.ai_overwrite_hold("搖", "摇", b)               # 登记的同义异体对：不论通道
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "wenyi")
    assert H.ai_overwrite_hold("木", "本", "wenyi", selfrev=True) is None      # 本书自审：异义字照旧
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "", selfrev=True)     # 自审也不改同义异体


def test_env_switch(monkeypatch):
    monkeypatch.setenv("GUJI_AI_OVERWRITE", "1")
    assert H.ai_overwrite_hold("木", "本", "wenyi") is None and H.ai_overwrite_hold("搖", "摇", "vision") is None
