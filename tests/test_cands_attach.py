"""给已发册待审卡现算 cands/1（review/cands_attach）：池、图像分、前后文重排、缺模型退图像序、挂卡。全部自造数据，假填空模型。"""
from __future__ import annotations
from guji_manager import waive as _waive

from guji_manager.review import cands_attach as ca

CARD = {"id": "b:1:1:2", "db": {"candidates": [["鶴", 0.9518], ["鶼", 0.9476]]}, "ref": {"char": "鷂"}}
CAND50 = [["鶴", 0.90], ["鴶", 0.85], ["鶼", 0.80]] + [[chr(0x4e00 + i), 0.5 - i / 100] for i in range(12)]
FAM = {"鴶": "鶴"}


class FakeLM:
    def __init__(self, table):
        self.table, self.seen = table, []

    def sem(self, left, right, chars):
        self.seen.append((left, right))
        return {c: self.table.get(c, -10.0) for c in chars}


def fuse(pool, sem, w):
    out = [(c, s + w * sem.get(c, -10.0), sem.get(c)) for c, s in pool]
    return sorted(out, key=lambda t: -t[1])


def test_final_of_merges_3a_and_3c_and_keeps_fam_of():
    f = ca.final_of(CARD, CAND50, FAM)
    d = {x["char"]: x["evidence"] for x in f["cands"]}
    assert d["鶴"] == {"a": {"sim": 0.9518}, "c": {"sim": 0.9}}                 # 3a 与 3c 都有的字两路证据并列
    assert d["鴶"] == {"c": {"sim": 0.85, "fam_of": "鶴"}}
    assert len(f["cands"]) == 10                                                  # 3a 两个都在 3c 前 10 里，去重后 10 个
    assert ca.pool_of(f)[0] == ("鶴", 0.9518)                                    # 图像分取 a／c 大者


def test_context_reorders_and_ref_stays_marked_without_pinning_first():
    lm = FakeLM({"鶼": -1.0, "鶴": -9.0})
    c = ca.cands_for_cells(CARD, CAND50, FAM, "左", "右", lm=lm, fuse=fuse, by="t")
    got = [x["c"] for x in c["list"]]
    assert got[:2] == ["鶼", "鶴"] and got[-1] == "鷂"                             # 填空把 鶼 抬到 鶴 前；整理本字不强排第一，仍在表里并标 ref
    assert lm.seen == [("左", "右")] and c["by"] == "t"
    d = {x["c"]: x["src"] for x in c["list"]}
    assert d["鶼"]["ctx"] == -1.0 and d["鶴"]["a"] == 0.9518 and d["鶴"]["c"] == 0.9 and d["鷂"] == {"ref": 1}


def test_without_lm_or_context_falls_back_to_image_order():
    for kw in ({"lm": None}, {"lm": FakeLM({}), "left": "", "right": ""}):
        left, right = kw.pop("left", "左"), kw.pop("right", "右")
        c = ca.cands_for_cells(CARD, CAND50, FAM, left, right, fuse=fuse, **kw)
        assert [x["c"] for x in c["list"]][:3] == ["鶴", "鶼", "鴶"] and c["list"][-1]["c"] == "鷂" and "ctx" not in c["list"][0]["src"]


def test_attach_sets_cands_on_matching_cards_only():
    cards = [{"id": "b:1:1:2"}, {"id": "b:1:1:3"}]
    assert ca.attach(cards, {"b:1:1:2": {"v": "cands/1", "list": [{"c": "甲"}]}}) == 1
    assert cards[0]["cands"]["v"] == "cands/1" and "cands" not in cards[1]


def test_ocr_view_and_fused_score_keeps_ocr_order_through_context():
    """3f 识别并进 3c 后：融合分 img 进池（4b 重排不丢识别次序），识别名次进 src.glyph_ocr，c.sim 仍是余弦。"""
    cands = [["鶴", 0.86], ["鴶", 0.85], ["鶼", 0.80]]
    ocr = [["鴶", 0.9], ["鶼", 0.5]]
    v = ca.ocr_view(cands, ocr, None, {}, 0.01)
    assert v["鴶"]["rank"] == 1 and v["鶼"]["rank"] == 2 and v["鶴"]["rank"] is None and v["鶴"]["s"] is None
    assert v["鴶"]["img"] > v["鶴"]["img"]                                       # 余弦只差 0.01，识别分差 0.01·ln(0.9/0.25) 把它反超
    assert ca.ocr_view(cands, [], None, {}, 0.01) == {} and ca.ocr_view(cands, ocr, None, {}, 0) == {}
    c = ca.cands_for_cells({"id": "b:1:1:2", "db": {"candidates": []}, "ref": None}, cands, {}, "", "", ocr=v, by="t")
    d = {x["c"]: x["src"] for x in c["list"]}
    assert d["鴶"]["glyph_ocr"] == {"rank": 1, "s": 0.9} and d["鴶"]["c"] == 0.85 and "glyph_ocr" not in d["鶴"]


def test_cands_for_cards_without_lm_stops_loudly(monkeypatch):
    """4b 填空模型缺 → 报错停下，不悄悄出 noctx 候选（CV4 12-21）；GUJI_ALLOW_NO_CTX_LM=1 才放行。"""
    import pytest
    from open_guji_cv.clustering import ctx_fill
    monkeypatch.setattr(ctx_fill, "shared", lambda: None)
    _waive.revoke(monkeypatch, "allow_no_ctx_lm")
    with pytest.raises(ca.NoCtxModel, match="4b 填空模型没加载"):
        ca.cands_for_cards("b", [CARD], ctx=None)


def test_empty_cands_why_and_attach_count():
    """CV3 12-22：现算后表为空要写原因（none／no_patch）；attach 只数有真候选的。"""
    e = ca.empty_cands(ca.WHY_NO_PATCH, "by1")
    assert e["why"] == "no_patch" and e["list"] == [] and e["v"] == "cands/1"
    cards = [{"id": "b:1:1:2"}, {"id": "b:1:1:3"}]
    assert ca.attach(cards, {"b:1:1:2": {"v": "cands/1", "list": [{"c": "甲"}]}, "b:1:1:3": ca.empty_cands("none")}) == 1
    assert cards[1]["cands"]["why"] == "none"


def test_carve_partners_appended_last_without_scores_and_only_when_3c_nonempty():
    carve = {"鶴": {"鷂"}, "鴶": {"鵠"}, "鶼": {"鶴"}}                  # 鶼／鶴 已在候选里：不重复并
    c = ca.cands_for_cells(CARD, CAND50, FAM, "", "", lm=None, carve=carve, by="t")
    lst = [x["c"] for x in c["list"]]
    base = [x["c"] for x in ca.cands_for_cells(CARD, CAND50, FAM, "", "", lm=None)["list"]]
    assert lst[:len(base)] == base                                        # 已有候选的次序不动
    assert "鷂" in lst and c["list"][lst.index("鷂")]["src"] == {"ref": 1}  # 整理本字保留并标 ref，不强排第一（不重复）
    assert lst.count("鷂") == 1
    assert (ca.cands_for_cells(CARD, [], {}, "", "", lm=None, carve=carve)
            == ca.cands_for_cells(CARD, [], {}, "", "", lm=None))        # 3c 空：不并伙伴（3c 为空多半是环境故障，不掩盖）
    d = {"id": "b:1:1:2", "db": {"candidates": [["甲", 0.9]]}}
    c2 = ca.cands_for_cells(d, [["乙", 0.8]], {}, "", "", lm=None, carve={"乙": {"丙"}, "甲": {"丁"}})
    assert [x["c"] for x in c2["list"]] == ["甲", "乙", "丁", "丙"]      # 图像分序在前；伙伴按种子顺序（3a 候选先、3c 首位后）排最后
    assert c2["list"][-1]["p"] is None and c2["list"][-1]["src"] == {}


def test_variant_tie_chars_join_cands_without_touching_pool():
    f = ca.final_of(CARD, CAND50, FAM)
    n0, pool0 = len(f["cands"]), ca.pool_of(f)
    assert ca.add_tie_partners(f, {"variant_tie": {"char": "鶴", "lib_top": "𪇗"}}) == 1     # 鶴 已在，只并 𪇗
    assert f["cands"][-1] == {"char": "𪇗", "p": None, "evidence": {}} and len(f["cands"]) == n0 + 1
    assert ca.pool_of(f) == pool0
    assert ca.add_tie_partners(f, {}) == 0
    assert ca.add_tie_partners({"cands": []}, {"variant_tie": {"char": "甲", "lib_top": "乙"}}) == 0   # 没有任何候选＝故障，不顶替


def test_variant_tie_doubt_classifies_as_variant_pair_not_unknown():
    from guji_manager.review import reasons as RS
    from guji_manager.review.pending_reason import PendingReason as R
    c = RS.Cell(id="b:1:1:1", char="甲", ref="乙", doubts=["variant_tie"], evidence={"variant_tie": {"char": "甲", "lib_top": "乙"}})
    assert RS.classify(c, RS.Context()) == R.VARIANT_PAIR


def test_iron_near_pair_adds_char_partner_ref_and_classifies_near_form_guard():
    from guji_manager.review import reasons as RS
    from guji_manager.review.pending_reason import PendingReason as R
    f = ca.final_of(CARD, CAND50, FAM)
    have = {x["char"] for x in f["cands"]}
    new = [c for c in "甲乙丙" if c not in have]
    assert ca.add_tie_partners(f, {"char": new[0], "iron_near_pair": {"partner": new[1], "ref": new[2], "gap": 0.1}}) == 3
    assert [x["char"] for x in f["cands"][-3:]] == new
    c = RS.Cell(id="b:1:1:1", char="甲", ref="乙", doubts=["iron_near_pair"], evidence={"iron_near_pair": {"partner": "丙", "ref": "乙"}})
    assert RS.classify(c, RS.Context()) == R.NEAR_FORM_GUARD


def test_iron_near_pair_without_ref_or_guard_and_by_demoted_from():
    from guji_manager.review import reasons as RS
    from guji_manager.review.pending_reason import PendingReason as R
    ev = {"guard": None, "iron_near_pair": {"partner": "丙", "gap": 0.1, "ref": None}}
    c = RS.Cell(id="b:39:5:9a", char="甲", ref=None, doubts=["iron_near_pair"], evidence=ev)      # 无参校本、guard 空
    assert RS.classify(c, RS.Context()) == R.NEAR_FORM_GUARD
    c2 = RS.Cell(id="b:51:2:6b", char="甲", ref=None, doubts=[], evidence={"guard": None, "demoted_from": {"by": "iron_near_pair"}})
    assert RS.classify(c2, RS.Context()) == R.NEAR_FORM_GUARD                                   # 疑问码缺失，靠 demoted_from.by
    c3 = RS.Cell(id="b:1:1:1", char="甲", ref=None, doubts=[], evidence={"demoted_from": {"by": "witness3"}})
    assert RS.classify(c3, RS.Context()) != R.NEAR_FORM_GUARD


def test_alt_product_applies_alt_view_for_alt_cols(monkeypatch):
    """备选列（char_decide.alt_cols）的 glyph_match／context_decision 读备选那份；没有备选列原样。"""
    import guji_manager._cv as cvm
    from guji_manager import alt_cut
    seen = []
    class Ctx:
        store = "S"
        def product(self, kind, page): return f"{kind}@{page}"
    monkeypatch.setattr(cvm, "alt_cols_of", lambda book, page, store=None: {10} if page == 4 else frozenset(), raising=False)
    monkeypatch.setattr(cvm, "alt_ids_of", lambda cols: {c: "a1" for c in cols}, raising=False)
    monkeypatch.setattr(cvm, "alt_view_view", lambda obj, kind, cols, ids: seen.append((obj, kind, set(cols), ids)) or f"view({obj})", raising=False)
    assert alt_cut.alt_product("b", Ctx(), "glyph_match", 4) == "view(glyph_match@4)" and seen[0][2] == {10}
    assert alt_cut.alt_product("b", Ctx(), "glyph_match", 5) == "glyph_match@5"


def test_alt_patch_key_of_uses_alt_key_for_alt_cols(monkeypatch):
    """备选列的字块图取备选键（p0004c10s7alt、半格 …alt a？按 cv alt_patch_key），非备选列返回 None 走主切法键。"""
    import guji_manager._cv as cvm
    from guji_manager import alt_cut

    class Ctx:
        store = "S"
    monkeypatch.setattr(cvm, "alt_cols_of", lambda book, page, store=None: {10} if page == 4 else frozenset(), raising=False)
    monkeypatch.setattr(cvm, "alt_patch_key", lambda key, cols: key.replace("c10", "c10").replace("s7", "s7alt") if "c10" in key else key, raising=False)
    assert alt_cut.alt_patch_key_of("b", Ctx(), 4, 10, 7) == "p0004c10s7alt"
    assert alt_cut.alt_patch_key_of("b", Ctx(), 4, 9, 7) is None       # 不在备选列
    assert alt_cut.alt_patch_key_of("b", Ctx(), 5, 10, 7) is None      # 别页没有备选列


def test_alt_patch_key_of_real_cv_key():
    """用真 cv 的 alt_patch_key：a1 的键是 …alt，半格接在后面。"""
    from guji_manager import _cv
    k = _cv.alt_patch_key("p0004c10s7a", frozenset({10}))
    assert k == "p0004c10s7alta"


def test_trait_p_copies_only_calibrated_keys(monkeypatch):
    """3d 校准过的概率进 p_map，原始分不进；没跑 3d 的页是空。"""
    from types import SimpleNamespace as NS
    rec = NS(evidence={"p_map": {"cut": 0.9, "defect": 0.39, "foreign": 0.19}, "calibrated_keys": ["defect", "foreign"]})
    raw = NS(evidence={"p_map": {"cut": 0.9}, "calibrated": False})
    monkeypatch.setattr(ca, "alt_product", lambda b, c, k, p: NS(by_id=lambda: {"b:1:2:3": rec, "b:1:2:4": raw}))
    assert ca.trait_p("b", object(), 1) == {"b:1:2:3": {"defect": 0.39, "foreign": 0.19}}
    def boom(*a): raise FileNotFoundError
    monkeypatch.setattr(ca, "alt_product", boom)
    assert ca.trait_p("b", object(), 1) == {} and ca.trait_p("b", None, 1) == {}
    from guji_manager import col_leak
    monkeypatch.setattr(ca, "alt_product", lambda b, c, k, p: NS(by_id=lambda: {"b:1:2:3": rec}))
    monkeypatch.setattr(col_leak, "ws_id", lambda: "988mhdsvsz")       # 康熙：校准表量过不准，不写
    assert ca.trait_p("b", object(), 1) == {}
    monkeypatch.setattr(col_leak, "ws_id", lambda: "988g89tszv")
    assert ca.trait_p("b", object(), 1)
