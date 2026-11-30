"""待审单预填补缺本字（GUJI-778，cv #2233 align_ref `ref_fill`）。"""
from types import SimpleNamespace

from guji_manager.review.cards import _ref_lacks, ref_fill_of
from guji_manager.review.proof_fields import pending_fields


def test_ref_fill_of_reads_models_and_dicts():
    ar = SimpleNamespace(ref_fill={
        "a": SimpleNamespace(char="首", src="维基文库三家註", match=12, ctx=14),
        "b": {"char": "尾", "src": "x", "match": 11, "ctx": 13},
        "c": {"char": "", "src": "x", "match": 0, "ctx": 0},
    })
    assert ref_fill_of(ar) == {
        "a": {"char": "首", "src": "维基文库三家註", "match": 12, "ctx": 14},
        "b": {"char": "尾", "src": "x", "match": 11, "ctx": 13},
    }


def test_ref_fill_of_old_cv_product_without_field():
    assert ref_fill_of(SimpleNamespace()) == {}
    assert ref_fill_of(SimpleNamespace(ref_fill=None)) == {}


def test_ref_lacks():
    assert _ref_lacks(None)
    assert _ref_lacks({"char": "〓"})
    assert _ref_lacks({"char": ""})
    assert not _ref_lacks({"char": "首"})


def test_pending_fields_ref_fill_separate_from_cands_and_reason():
    card = {"id": "x", "doubts": [], "pending_reason": "ref_lacuna",
            "ref_fill": {"char": "首", "src": "维基文库三家註", "match": 12, "ctx": 14}}
    f = pending_fields(card)
    assert f["ref_fill"] == {"c": "首", "src": "ref_fill", "label": "维基文库三家註", "match": 12, "ctx": 14}
    assert f["pending_reason"] == "ref_lacuna"      # 原因不变
    assert "cands" not in f and "ref" not in f      # 不并进候选表、不冒充整理本字
    assert "ref_fill" not in pending_fields({"id": "x", "doubts": []})
