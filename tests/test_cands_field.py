"""待审格候选 `cands/1`（候选字线）：排序、来源、整理本字、族键、空表、点选记录、进待审单。全部自造数据。"""
from __future__ import annotations

from guji_manager.review import cands_field as cf
from guji_manager.review.proof_fields import pending_fields

FINAL = {"cands": [
    {"char": "鶴", "p": None, "evidence": {"a": {"sim": 0.9518}, "c": {"sim": 0.9095}}},
    {"char": "鶼", "p": None, "evidence": {"a": {"sim": 0.9476}, "c": {"sim": 0.8725}}},
    {"char": "鴶", "p": None, "evidence": {"c": {"sim": 0.80, "fam_of": "鶴"}}},
    {"char": "鷂", "p": None, "evidence": {"b": {"group": "g", "cnn_small": 0.4}}},
]}
RANK = {"ran": True, "ranked": [["鶼", 0.95, 0.9476, -1.58], ["鶴", 0.90, 0.9518, -8.11], ["鴶", 0.83, 0.80, -3.0]]}


def test_order_follows_context_rank_then_image_for_the_rest():
    c = cf.build_cands(FINAL, RANK, by="t")
    assert [x["c"] for x in c["list"]] == ["鶼", "鶴", "鴶", "鷂"]      # 融合分在前；没进融合的（鷂）排后
    assert c["v"] == "cands/1" and c["top"] == 3 and c["p_other"] is None and c["by"] == "t"
    assert all(x["p"] is None for x in c["list"])


def test_sources_recorded_per_char():
    c = cf.build_cands(FINAL, RANK)
    d = {x["c"]: x for x in c["list"]}
    assert d["鶴"]["src"] == {"a": 0.9518, "c": 0.9095, "ctx": -8.11}
    assert d["鴶"]["src"]["c"] == 0.8 and d["鴶"]["fam"] == "鶴" and d["鶴"]["fam"] == "鶴"
    assert d["鷂"]["src"] == {"b": {"cnn_small": 0.4}}


def test_ref_char_goes_first_and_is_marked_even_when_not_in_pool():
    c = cf.build_cands(FINAL, RANK, ref="鷂")
    assert [x["c"] for x in c["list"]][:2] == ["鷂", "鶼"] and c["list"][0]["src"]["ref"] == 1
    c2 = cf.build_cands(FINAL, RANK, ref="鴻")
    assert c2["list"][0]["c"] == "鴻" and c2["list"][0]["src"] == {"ref": 1}


def test_fill_hint_goes_second_marked_also_with_ref_when_different():
    """补缺本读法（hint）：插第二位、src.ref_fill=1，不排第一（有 ref 时 ref 第一、hint 紧随其后）；与 ref 相同不重复；不在池里也进表。"""
    c = cf.build_cands(FINAL, RANK, hint="鷂")
    assert [x["c"] for x in c["list"]][:3] == ["鶼", "鷂", "鶴"] and c["list"][1]["src"]["ref_fill"] == 1
    c2 = cf.build_cands(FINAL, RANK, hint="鴻")
    assert c2["list"][1]["c"] == "鴻" and c2["list"][1]["src"] == {"ref_fill": 1}
    c3 = cf.build_cands(FINAL, RANK, ref="鷂", hint="鴻")
    assert [x["c"] for x in c3["list"]][:2] == ["鷂", "鴻"] and c3["list"][0]["src"]["ref"] == 1 and c3["list"][1]["src"] == {"ref_fill": 1}
    c4 = cf.build_cands(FINAL, RANK, ref="鷂", hint="鷂")
    assert [x["c"] for x in c4["list"]].count("鷂") == 1 and "ref_fill" not in c4["list"][0]["src"]
    assert "ref_fill" not in cf.build_cands(FINAL, RANK)["list"][0]["src"]


def test_without_context_rank_falls_back_to_image_sim():
    c = cf.build_cands(FINAL, None)
    assert [x["c"] for x in c["list"]][:3] == ["鶴", "鶼", "鴶"]
    c = cf.build_cands(FINAL, {"ran": False, "ranked": []})
    assert c["list"][0]["c"] == "鶴"


def test_empty_returns_none_and_max_list_caps():
    assert cf.build_cands(None, None) is None and cf.build_cands({"cands": []}, None, ref="x1") is None
    big = {"cands": [{"char": chr(0x4e00 + i), "evidence": {"c": {"sim": 1 - i / 100}}} for i in range(50)]}
    assert len(cf.build_cands(big, None)["list"]) == cf.MAX_LIST


def test_pick_fields():
    c = cf.build_cands(FINAL, RANK)
    assert cf.pick_fields(c, "鶴") == {"pick_from": ["a", "c", "ctx"], "pick_rank": 2, "pick_shown": True}
    assert cf.pick_fields(c, "鷂") == {"pick_from": ["b"], "pick_rank": 4, "pick_shown": False}
    assert cf.pick_fields(c, "鷂", shown=["鷂"])["pick_shown"] is True          # 卡上原有按钮里就有
    assert cf.pick_fields(c, "鴻") == {"pick_from": [], "pick_rank": None, "pick_shown": False}
    assert cf.pick_fields(None, "鴻", shown=["鴻"]) == {"pick_from": [], "pick_rank": None, "pick_shown": True}


def test_cands_pass_through_pending_fields():
    c = cf.build_cands(FINAL, RANK)
    assert pending_fields({"cands": c})["cands"] == c
    assert "cands" not in pending_fields({"cands": {"list": []}})
    assert "cands" not in pending_fields({})


def test_calibrated_p_goes_first_and_is_copied_and_p_map_passes_through():
    fin = {"cands": [
        {"char": "官", "p": 0.6, "evidence": {"a": {"sim": 0.9}}},
        {"char": "宮", "p": 0.3, "evidence": {"a": {"sim": 0.95}}},
        {"char": "宫", "p": None, "evidence": {"a": {"sim": 0.99}}}], "p_src": "near:cnn_small", "p_map": {"cut": 0.1}}
    c = cf.build_cands(fin, None)
    assert [x["c"] for x in c["list"]] == ["官", "宮", "宫"] and [x["p"] for x in c["list"]] == [0.6, 0.3, None]
    assert c["p_map"] == {"cut": 0.1} and c["p_other"] is None
    assert "p_map" not in cf.build_cands(FINAL, RANK)


def test_src_glyph_ocr_passthrough():
    """cv 3f 单字识别的 evidence.glyph_ocr 透传到 src.glyph_ocr；没有就不带键。"""
    from guji_manager.review import cands_field as C
    r = C.build_cands({"cands": [{"char": "甲", "p": None, "evidence": {"glyph_ocr": {"rank": 1, "s": 0.97}}},
                                  {"char": "乙", "p": None, "evidence": {}}]}, None)
    by = {x["c"]: x for x in r["list"]}
    assert by["甲"]["src"]["glyph_ocr"] == {"rank": 1, "s": 0.97}
    assert "glyph_ocr" not in by["乙"]["src"]



def test_sparse_3c_final_without_c_evidence():
    """cv 按需 3c（只给未放行＋弱通道的格算）：没触发的格收尾 evidence 没有 c，候选只有 3a 来源，照常出表、不崩。"""
    final = {"cands": [{"char": "鶴", "p": None, "evidence": {"a": {"sim": 0.9}}},
                       {"char": "鸖", "p": None, "evidence": {"a": {"sim": 0.8}}}]}
    out = cf.build_cands(final, None, "鶴", by="t")
    assert [x["c"] for x in out["list"]] == ["鶴", "鸖"]
    assert all("c" not in x["src"] for x in out["list"]) and out["list"][1]["src"]["a"] == 0.8


# ── 识别首选≥0.95 排到「只有整理本证据」的整理本字前面（GM4 12-23 康熙 04）────────────────

def _ocr_final(ref_a=None, top_s=0.98, ref_p=None, ref_rank=5):
    ev_ref = {"c": {"sim": 0.91}, "glyph_ocr": {"rank": ref_rank, "s": 0.001}}
    if ref_a is not None:
        ev_ref["a"] = {"sim": ref_a}
    return {"cands": [
        {"char": "美", "p": None, "evidence": {"a": {"sim": 0.95}, "c": {"sim": 0.96}, "glyph_ocr": {"rank": 1, "s": top_s}}},
        {"char": "羙", "p": ref_p, "evidence": ev_ref},
        {"char": "羡", "p": None, "evidence": {"a": {"sim": 0.90}}},
    ]}


import pytest


@pytest.fixture(autouse=True)
def _variant_pairs(monkeypatch):
    """登记异体对用自造的：美/羙 算，别的不算（不读 cv 登记表）。"""
    monkeypatch.setattr(cf, "_registered_variant", lambda a, b: {a, b} == {"美", "羙"})


def test_ocr_first_off_by_default(monkeypatch):
    monkeypatch.delenv(cf.OCR_FIRST_ENV, raising=False)
    assert cf.build_cands(_ocr_final(), None, ref="羙")["list"][0]["c"] == "羙"


def test_ocr_first_moves_ocr_top_ahead_of_ref_only_char(monkeypatch):
    monkeypatch.setenv(cf.OCR_FIRST_ENV, "1")
    c = cf.build_cands(_ocr_final(), None, ref="羙")
    assert [x["c"] for x in c["list"]] == ["美", "羙", "羡"]          # 只改先后，不删
    assert c["list"][1]["src"]["ref"] == 1 and "ref" not in c["list"][0]["src"]


def test_ocr_first_keeps_ref_when_it_has_other_evidence(monkeypatch):
    monkeypatch.setenv(cf.OCR_FIRST_ENV, "1")
    first = lambda f, r=None, ref="羙": cf.build_cands(f, r, ref=ref)["list"][0]["c"]   # noqa: E731
    assert first(_ocr_final(top_s=0.94)) == "羙"                     # 把握不到 0.95
    assert first(_ocr_final(ref_a=0.97)) == "羙"                     # 字形库支持（库相似度最高）
    assert first(_ocr_final(ref_p=0.8)) == "羙"                      # 校准 p
    # 识别首选就是整理本字：
    f = _ocr_final(); f["cands"][0]["evidence"]["glyph_ocr"]["rank"] = 2; f["cands"][1]["evidence"]["glyph_ocr"]["rank"] = 1
    assert first(f) == "羙"
    rk = {"ran": True, "ranked": [["美", 0.9, 0.95, -9.0], ["羙", 0.8, 0.91, -5.0], ["羡", 0.7, 0.9, -8.0]]}
    assert first(_ocr_final(), rk) == "羙"                           # 上下文支持（logp 高 4）
    rk2 = {"ran": True, "ranked": [["美", 0.9, 0.95, -6.0], ["羙", 0.8, 0.91, -5.0], ["羡", 0.7, 0.9, -8.0]]}
    assert first(_ocr_final(), rk2) == "美"                          # 只高 1，不算


def test_ocr_first_noop_without_ocr_scores(monkeypatch):
    monkeypatch.setenv(cf.OCR_FIRST_ENV, "1")
    assert cf.build_cands(FINAL, RANK, ref="鷂")["list"][0]["c"] == "鷂"     # 没有识别分的书一格不变
    assert [x["c"] for x in cf.build_cands(FINAL, RANK)["list"]] == ["鶼", "鶴", "鴶", "鷂"]


def test_ocr_first_needs_registered_variant_and_second_support(monkeypatch):
    monkeypatch.setenv(cf.OCR_FIRST_ENV, "1")
    monkeypatch.setattr(cf, "_registered_variant", lambda a, b: False)
    assert cf.build_cands(_ocr_final(), None, ref="羙")["list"][0]["c"] == "羙"          # 不是登记对：不挪
    monkeypatch.setattr(cf, "_registered_variant", lambda a, b: True)
    f = _ocr_final()
    f["cands"][0]["evidence"]["a"]["sim"] = 0.80; f["cands"][0]["evidence"]["c"]["sim"] = 0.85   # 库、图都不支持识别首选
    assert cf.build_cands(f, None, ref="羙")["list"][0]["c"] == "羙"
