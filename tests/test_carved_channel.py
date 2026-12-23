from guji_manager.collect import release_gate
from guji_manager.release_write_guard import carved_form_problem as f


def test_carved_pass_and_block():
    assert f({"shape": "撃", "lib1": "撃", "vision": "撃"}) is None
    assert f({"shape": "撃", "lib1": "撃", "vision": "擊"})            # 看图不同
    assert f({"shape": "撃", "lib1": "擊", "vision": "撃"})            # 库首位不同
    assert f({"shape": "撃", "lib1": "撃", "vision": "撃", "unclear": 1})
    assert f({"shape": "撃", "lib1": "撃"})                            # 没有看图


def test_release_gate_carved_not_blocked_as_pick2():
    r = {"release": "carved", "lib1": "删", "vision": "删"}
    assert release_gate("删", "删", "刪", r, {}) is None
