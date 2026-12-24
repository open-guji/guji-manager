from guji_manager.collect import release_gate
from guji_manager.release_write_guard import carved_form_problem as f


def test_carved_pass_and_block():
    assert f({"shape": "撃", "lib1": "撃", "vision": "撃", "lib1_ref_only": False}) is None
    assert f({"shape": "撃", "lib1": "撃", "vision": "擊"})            # 看图不同
    assert f({"shape": "撃", "lib1": "擊", "vision": "撃"})            # 库首位不同
    assert f({"shape": "撃", "lib1": "撃", "vision": "撃", "unclear": 1})
    assert f({"shape": "撃", "lib1": "撃"})                            # 没有看图


def test_release_gate_carved_not_blocked_as_pick2():
    r = {"release": "carved", "lib1": "删", "vision": "删", "lib1_ref_only": False}
    assert release_gate("删", "删", "刪", r, {}) is None


def test_lib1_ref_only_blocked_and_missing_key_needs_nonref():
    base = {"shape": "為", "lib1": "為", "vision": "為"}
    assert f({**base, "lib1_ref_only": True})                       # 只靠整理本入库
    assert f(base)                                                    # 旧产物：没键也没查来源
    assert f({**base, "lib1_nonref": 0})
    assert f({**base, "lib1_nonref": 1}) is None                      # 脚本查到 ≥1 个非整理本刻例
    assert f({**base, "lib1_ref_only": False}) is None


def test_lib_tie_blocks():
    base = {"shape": "擊", "lib1": "擊", "vision": "擊", "lib1_ref_only": False}
    assert f({**base, "lib_gap": 0.003})
    assert f({**base, "lib_tie": True})
    assert f({**base, "lib_gap": 0.02}) is None


def test_gate_blocks_variant_pair_by_wenyi():
    """GUJI-869（用户 12-23 19:28 PST）：含义相同的异体对（登记异体对、未被码位表归一）文意高置信也不放；含义不同的形近字照放。"""
    from guji_manager.collect import release_gate
    r = {"conf": "high", "ab": ["高", "高"], "conf_ab": ["high", "high"]}
    why = release_gate("高", "髙", "高", r, {})
    assert why and "异体对" in why
    r2 = {"conf": "high", "ab": ["大", "大"], "conf_ab": ["high", "high"]}
    assert "异体对" not in (release_gate("大", "太", "大", r2, {}) or "")
