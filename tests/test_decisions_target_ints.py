"""提交决定前拒 target.slot／col／page 不是整数（后汉书 12-23：sanshi-gold 批把夹注半格 '8a' 写进 slot，整本书自检炸）。"""
import pytest

from guji_manager.decisions_sync import check_keys


def _i(i, **t):
    return {"id": i, "unit": "cell", "cellKey": "05:21:8:8a", "extra": {"_ev": {"target": {"step": "web", "key": "05:21:8:8a", **t}}}}


def test_int_slot_ok():
    check_keys([_i("a", page=21, col=8, slot=8), _i("b"), {"id": "c", "unit": "cell", "cellKey": "k", "extra": {}}])


def test_string_slot_rejected():
    with pytest.raises(ValueError) as e:
        check_keys([_i("a", slot=8), _i("b", slot="8a")])
    assert "b（target.slot='8a'）" in str(e.value) and "a（" not in str(e.value)


def test_string_page_and_bool_rejected():
    with pytest.raises(ValueError):
        check_keys([_i("a", page="21")])
    with pytest.raises(ValueError):
        check_keys([_i("a", col=True)])
