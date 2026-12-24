from guji_manager import land_stop as S


def _row():
    return {"map": {"1:1:1": 10, "1:1:2": 11}, "boxes": {"1:1:1": [100, 100, 100, 100], "1:1:2": [100, 200, 100, 100]}, "chars": {"1:1:1": "甲"}}


def test_bt_frame_ok_and_shifted():
    cells = [{"a": "1:1:1", "box": [100, 100, 100, 100]}, {"a": "1:1:2", "box": [100, 200, 100, 100]}]
    assert S.bt_frame_check("1:1:1", 10, cells, _row(), text_char="甲")[0] is None
    sh = [{"a": "1:1:1", "box": [37, 100, 100, 100]}, {"a": "1:1:2", "box": [37, 200, 100, 100]}]   # 整页平移 63px 估得出
    assert S.bt_frame_check("1:1:1", 10, sh, _row(), text_char="甲")[0] is None


def test_bt_frame_misbound_held():
    cells = [{"a": "1:1:1", "box": [100, 300, 100, 100]}, {"a": "1:1:2", "box": [100, 400, 100, 100]}]
    assert S.bt_frame_check("1:1:1", 10, cells, _row(), text_char="甲")[0] is not None
    assert S.bt_frame_check("1:1:1", 10, [{"a": "1:1:1", "box": [100, 100, 100, 100]}], None)[0]
