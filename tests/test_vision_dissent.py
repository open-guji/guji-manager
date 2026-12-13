from guji_manager.collect import release_gate


def test_vision_dissent_blocks_b_tier():
    r = {"conf": "high", "vis": {"c": "末", "conf": "high"}}
    assert "看图读" in release_gate("未", "未", "未", r, {}, carve={}, groups={})
    r2 = {"conf": "high", "vis": {"c": "未"}}
    assert release_gate("未", "未", "未", r2, {}, carve={}, groups={}) is None


def test_vision_dissent_skips_context_only_group():
    r3 = {"conf": "high", "vis": {"c": "已"}}
    assert release_gate("己", "已", "", r3, {"己": {"已"}}, carve={}, groups={}) is None


def test_ctx_route_opposes_vision_choice():
    r = {"conf": "high", "ctx_c": "王", "ctx_conf": "high"}
    assert "文意路" in release_gate("玉", "王", "玉", r, {}, carve={}, groups={})
    r2 = {"conf": "high", "ctx_c": "王", "ctx_conf": "low"}
    assert release_gate("玉", "王", "玉", r2, {}, carve={}, groups={}) is None
    r3 = {"conf": "high", "in_name": True}
    assert "人名" in release_gate("玉", "王", "玉", r3, {}, carve={}, groups={})


def test_in_name_holds_a_tier():
    """千干 12-12 进 A 档后，专名（安叔千）里的混用字仍留人审；不带 in_name 的 A 档照放。"""
    pairs = {"千": {"干"}, "干": {"千"}}
    r = {"conf": "high", "in_name": True, "ctx": {"left": "安叔", "right": ""}}
    assert "人名" in release_gate("千", "干", "", r, pairs, carve={}, groups={})
    assert release_gate("千", "干", "", {"conf": "high"}, pairs, carve={}, groups={}) is None


def test_vision_reads_unified_field():
    """统一字段 vis.reads（GM3 12-13）：任一路读出与 AI 字不同的字就算相反。"""
    r = {"conf": "high", "vis": {"reads": [{"c": "未", "conf": "high"}, {"c": "末", "conf": "mid"}]}}
    assert "看图读「末」" in release_gate("未", "未", "未", r, {}, carve={}, groups={})
    r2 = {"conf": "high", "vis": {"reads": [{"c": "未", "conf": "high"}]}}
    assert release_gate("未", "未", "未", r2, {}, carve={}, groups={}) is None


def test_overturn_kind_no_evidence_below_001():
    from guji_manager.collect import overturn_kind
    assert overturn_kind("千", "干", "", 0.003) == "no_evidence"
    assert overturn_kind("千", "干", "", 0.02) == "overturn"
    assert overturn_kind("千", "干", "", None) == "overturn_unknown_margin"
    assert overturn_kind("千", "千", "", 0.0) == "" and overturn_kind("千", "", "", 0.0) == ""
