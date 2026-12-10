from guji_manager.collect import release_gate


def test_vision_dissent_blocks_b_tier():
    r = {"conf": "high", "vis": {"c": "末", "conf": "high"}}
    assert "看图读" in release_gate("未", "未", "未", r, {}, carve={}, groups={})
    r2 = {"conf": "high", "vis": {"c": "未"}}
    assert release_gate("未", "未", "未", r2, {}, carve={}, groups={}) is None


def test_vision_dissent_skips_context_only_group():
    r3 = {"conf": "high", "vis": {"c": "已"}}
    assert release_gate("己", "已", "", r3, {"己": {"已"}}, carve={}, groups={}) is None
