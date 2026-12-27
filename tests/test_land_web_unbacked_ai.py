"""land-web --include-ai：老 AI 事件没有合法 basis_class 不落（与首发、换包同判断）。"""
from guji_manager.launch.v01 import is_unbacked_ai_char

def _row(pj, key="26:12:6:15"):
    return {"value": "已", "extra": pj, "cell_key": key}

def test_old_wenyi_majority_without_basis_class_is_unbacked():
    assert is_unbacked_ai_char(_row({"basis": "wenyi_majority"}), "已", 2224, set())

def test_valid_basis_class_is_backed():
    assert not is_unbacked_ai_char(_row({"basis": "wenyi_majority", "basis_class": "文意"}), "已", 2224, set())

def test_jiazhu_without_s25_is_unbacked():
    assert is_unbacked_ai_char(_row({"basis": "wenyi_2lu", "basis_class": "文意"}, key="26:12:6:15a"), "已", 2224, set())
