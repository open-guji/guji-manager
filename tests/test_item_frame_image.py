"""卡框页图校验（来信 #103）：框所用页图和书文 cord／本机现行页图不是同一版就不写框。"""
from guji_manager.review import item_frame as F


def _frame(cord, now, miss):
    return F.frame_of_u("30", 7, {}, cell_of=lambda u, b: "30:123:2:4",
                        index_of=lambda b, p: ({(2, 4, ""): ([10, 20, 60, 90], "char")}, "a" * 64 + "+" + "b" * 64, [100, 200], {}),
                        meta_of=lambda b, p: {"page_img_sha": "a" * 64},
                        cord_sha=lambda v, p: cord, now_sha=lambda v, p: now, miss=miss)


def test_same_image_keeps_box():
    assert _frame("a" * 64, "a" * 64, [])["xywh"] == [40, 20, 50, 70]


def test_unreadable_side_is_not_compared():
    assert _frame(None, None, []) is not None


def test_book_text_on_old_image_drops_box_and_reports():
    miss = []
    assert _frame("b" * 64, "a" * 64, miss) is None
    assert "页图换过版" in miss[0] and "不写框" in miss[0]


def test_products_older_than_current_image_drop_box():
    miss = []
    assert _frame(None, "c" * 64, miss) is None
    assert "产物过时" in miss[0]
