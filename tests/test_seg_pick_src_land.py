"""切分档票按 pick_src 定字算不算数（GM2 12-23，GM4 提议、用户在卡上选「照落」）：
machine／preselect 不算；cand／alt／custom／symbol 且用户本人 → 照落（字≠页面现字也落）；非本人、旧票仍按 0.8.110 规矩。"""
import pytest

from guji_manager.feedback import web_votes as W
from guji_manager import land_web as L


@pytest.fixture(autouse=True)
def _owner(monkeypatch):
    monkeypatch.setattr(W, "_is_owner_vote", lambda v: v.get("voter") == "me")
    monkeypatch.setattr(W, "_allowed_cards", lambda: set())


def v(**kw):
    return {"choice": "cut", "char": "㕘", "shown": "昇", "item": "pi_x", "voter": "me", **kw}


@pytest.mark.parametrize("src", ["cand", "alt", "custom", "symbol"])
def test_owner_pick_lands_even_if_differs_from_shown(src):
    assert W.vote_char(v(pick_src=src)) == "㕘"


@pytest.mark.parametrize("src", ["machine", "preselect"])
def test_machine_and_preselect_do_not_count(src):
    assert W.vote_char(v(pick_src=src, shown="㕘")) == ""      # 字与现字相同也不算字（只当切坏）
    assert W.vote_char(v(pick_src=src)) == ""


def test_non_owner_and_old_votes_keep_0_8_110_rule():
    assert W.vote_char(v(pick_src="cand", voter="reader")) == ""          # 非本人：字≠现字不落
    assert W.vote_char(v(pick_src="cand", voter="reader", shown="㕘")) == "㕘"   # 字＝现字照旧
    assert W.vote_char({k: x for k, x in v().items() if k != "pick_src"}) == ""   # 没有 pick_src 的旧票


def test_other_choices_untouched():
    assert W.vote_char({"choice": "char", "char": "字", "shown": "x", "pick_src": "machine"}) == "字"


def test_land_web_payload_uses_same_function():
    assert L.vote_payload(v(pick_src="custom")).get("shape") == "㕘"
    assert L.vote_payload(v(pick_src="preselect")).get("shape") is None
