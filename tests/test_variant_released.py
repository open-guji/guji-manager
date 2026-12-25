"""放开表（cv variant_released_pairs.tsv）：只在整理本字、机器首选、要放的字三者相同时放开。"""
import pytest

from guji_manager.ai_hold import registered_variant, released_agree
from guji_manager.near_pairs import released_pairs

pytestmark = pytest.mark.skipif(not released_pairs(), reason="cv 还没带放开表")


@pytest.mark.parametrize("new,other", [("揚", "楊"), ("侯", "候"), ("能", "熊"), ("皃", "兒")])
def test_released_only_when_both_sources_agree(new, other):
    assert released_agree(new, other, new, new)
    assert not released_agree(new, other, new, other)
    assert not released_agree(new, other, other, new)
    assert not released_agree(new, other, None, new)
    assert registered_variant(new, other)


@pytest.mark.parametrize("new,other", [("庄", "莊"), ("徳", "德"), ("脩", "修"), ("泾", "涇"), ("宫", "宮")])
def test_true_variants_never_released(new, other):
    assert not released_agree(new, other, new, new)
    assert registered_variant(new, other)
