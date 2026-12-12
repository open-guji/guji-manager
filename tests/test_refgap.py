"""参校缺字判定唯一入口（12-12，Kanripo □ 当真参校字的彻底修复）。与 cv utils/gap.is_ref_missing 同口径。"""
import pytest

from guji_manager.refgap import ref_missing
from guji_manager.review.reasons import ref_missing as reasons_rm
from guji_manager.taxonomy import _MISSING_REF


@pytest.mark.parametrize("g", ["□", "〓", "▣", "■", "⬤", "▲", "ခ", "", "\U000f0001"])
def test_missing(g):
    assert ref_missing(g) and reasons_rm(g) and g in _MISSING_REF


@pytest.mark.parametrize("g", [None, "", "字", "口", "囗", "日", "○", "〇"])
def test_not_missing(g):
    assert not ref_missing(g) and not reasons_rm(g)


def test_taxonomy_missing_ref_blank_and_none():
    assert "" in _MISSING_REF and None in _MISSING_REF and "字" not in _MISSING_REF


def test_causes_box_is_a2():
    from guji_manager.review.causes import cause_of
    for g in ("□", "〓"):
        assert cause_of({"char": "甲"}, {"align_char": g}, None, None)[0] == "A2"
