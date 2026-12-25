"""放开表（cv variant_released_pairs.tsv）：意思不同的字对不当同义异体拦，真异体照旧拦。"""
import pytest

from guji_manager.ai_hold import registered_variant
from guji_manager.near_pairs import released_pairs

pytestmark = pytest.mark.skipif(not released_pairs(), reason="cv 还没带放开表")


@pytest.mark.parametrize("pair", ["揚楊", "侯候", "能熊", "兒皃"])
def test_released(pair):
    assert not registered_variant(*pair)


@pytest.mark.parametrize("pair", ["庄莊", "徳德", "脩修", "泾涇", "宫宮"])
def test_still_held(pair):
    assert registered_variant(*pair)
