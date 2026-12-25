from guji_manager.collect import release_gate
from guji_manager.release_write_guard import carved_form_problem as _f

#: 刻形判法 v2 要的字段（CV0 12-24 775）：分差、首位刻例号、刻例来路（用户本人裁）、刻例所在格≠本格
V2 = {"lib_gap": 0.05, "cand_id": "c1", "cand_origin": {"level": "human", "how": "cluster_pick", "event": "e1"}, "cand_u": 7, "u": 8}


def f(p):
    return _f({**V2, **p})


def test_carved_pass_and_block():
    assert f({"shape": "撃", "lib1": "撃", "vision": "撃", "lib1_ref_only": False}) is None
    assert f({"shape": "撃", "lib1": "撃", "vision": "擊"})            # 看图不同
    assert f({"shape": "撃", "lib1": "擊", "vision": "撃"})            # 库首位不同
    assert f({"shape": "撃", "lib1": "撃", "vision": "撃", "unclear": 1})
    assert f({"shape": "撃", "lib1": "撃"})                            # 没有看图


def test_release_gate_carved_not_blocked_as_pick2():
    r = {**V2, "release": "carved", "lib1": "删", "vision": "删", "lib1_ref_only": False}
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


def test_v2_hard_conditions():
    base = {"shape": "擊", "lib1": "擊", "vision": "擊", "lib1_ref_only": False}
    assert f(base) is None
    assert _f({**V2, **base, "lib_gap": None})                                   # 分差取不到＝待审
    assert _f({k: v for k, v in {**V2, **base}.items() if k != "lib_gap"})
    assert f({**base, "shape_rerank": True})                                      # 四对改排
    assert f({**base, "lib2_filler": True})                                       # 对家补位、对手侧没刻例
    assert f({**base, "lib2_filler": True, "lib2_real_n": 0})
    assert f({**base, "lib2_filler": True, "lib2_real_n": 2}) is None
    assert _f({k: v for k, v in {**V2, **base}.items() if k != "cand_id"})        # 没有刻例号
    for bad in (None, {"level": "ai", "how": "cluster_pick", "event": "e"}, {"level": "human", "how": "default_page_click", "event": "e"},
                {"level": "human", "how": "cluster_pick"}, {"level": "human", "how": "card_bulk", "event": "e"}):
        assert f({**base, "cand_origin": bad}), bad                               # 来路不是用户本人裁／查不清
    for how in ("cluster_pick", "card_self_judged", "anchor_replay_same_char"):
        assert f({**base, "cand_origin": {"level": "human", "how": how, "event": "e"}}) is None
    assert f({**base, "cand_u": 8})                                               # 刻例就是本格自己
    assert _f({k: v for k, v in {**V2, **base}.items() if k != "cand_u"})         # 没带 cand_u 核不了
