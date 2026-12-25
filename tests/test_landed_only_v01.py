"""首发闸与换包：landed_only／keep_only 补记事件按没依据算（b1fa1bfc 的测试，原挂在删行闸的测试文件里，0.8.145 不带删行闸，单列）。"""

def test_landed_only_event_is_unbacked_for_first_release_and_swap():
    """首发闸（blank_unbacked_ai）和换包（unbacked_ai）共用 is_unbacked_ai_char：landed_only 补记事件按没依据算；普通补了依据的照常放。"""
    import json
    from guji_manager.launch.v01 import is_unbacked_ai_char
    mk = lambda p: {"value": "户", "extra": json.dumps({"_ev": {"p": p}})}      # noqa: E731
    assert is_unbacked_ai_char(mk({"basis_class": "机器首选同字", "landed_only": True, "keep_only": True}), "户", 5, set())
    assert is_unbacked_ai_char(mk({"basis_class": "机器测量", "landed_only": True}), "户", 5, set())
    assert not is_unbacked_ai_char(mk({"basis_class": "机器首选同字"}), "户", 5, set())
    assert not is_unbacked_ai_char(mk({"basis_class": "机器首选同字", "landed_only": True}), "户", 5, {5})     # 有人裁的格不算
