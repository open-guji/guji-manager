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
    assert H.ai_overwrite_hold("日", "曰", "wenyi_majority") is None          # 日曰是 wenyi.json 的混用字组（GM3 12-24 取代「只放己已巳」）
    assert "留现字" in H.ai_overwrite_hold("日", "曰", "wenyi", book="全唐文")   # 全唐文日曰按书覆盖为 partial，不豁免
    assert "留现字" in H.ai_overwrite_hold("未", "末", "wenyi")                # 未末 partial 不豁免
    assert "留现字" in H.ai_overwrite_hold("予", "子", "wenyi")                # 其他形近异义组不豁免
    for a, b in (("千", "干"), ("戍", "戌"), ("汨", "汩"), ("冑", "胄"), ("天", "夭")):
        assert H.ai_overwrite_hold(a, b, "wenyi") is None
    for ph in ("□", "〓", "▣", "", "\ue000"):
        assert H.ai_overwrite_hold(ph, "子", "wenyi") is None                  # 缺字补字不被误挡
    assert "留现字" in H.ai_overwrite_hold("太", "大", "")                    # 老批没记 basis 按文意
    for a, b in (("己", "已"), ("已", "巳"), ("巳", "己")):
        assert H.ai_overwrite_hold(a, b, "wenyi") is None                      # 己已巳放开
    assert "留现字" in H.ai_overwrite_hold("己", "子", "wenyi")               # 只放组内互改


def test_vision_channels_pass_for_different_meaning_but_not_registered_variants():
    for b in ("vision", "carved_form", "blind2", "jiazhu_song"):
        assert H.ai_overwrite_hold("木", "本", b) is None
        assert "同义异体" in H.ai_overwrite_hold("搖", "摇", b)               # 登记的同义异体对：不论通道
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "wenyi")
    assert "留现字" in H.ai_overwrite_hold("木", "本", "wenyi", selfrev=True)  # 本书自审也过闸（GM3 12-24，CV0 令）
    assert H.ai_overwrite_hold("己", "已", "", selfrev=True) is None           # 自审里混用字组照放
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "", selfrev=True)     # 自审也不改同义异体


def test_env_switch(monkeypatch):
    monkeypatch.setenv("GUJI_AI_OVERWRITE", "1")
    assert H.ai_overwrite_hold("木", "本", "wenyi") is None and H.ai_overwrite_hold("搖", "摇", "vision") is None


def test_book_id_maps_to_book_name_for_partial_override():
    """land-web 传的是书 id：全唐文日曰按书覆盖为 partial，书 id 也要认（旧写法只认书名，id 会漏成豁免）。"""
    from guji_manager import cand_gate as G
    G._MIXED_GROUPS = None
    assert not G.keep_existing_exempt("日", "曰", book="995ejelvk0")
    assert not G.keep_existing_exempt("日", "曰", book="全唐文")
    assert G.keep_existing_exempt("日", "曰", book="988g89tszv")
