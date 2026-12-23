from guji_manager.wenyi_batch import merge_extra_cand


def test_extra_cand_merged_in_order_without_marking():
    c = {"lib_top": ["閨", "閏", "聞", "門"], "near_pair": "閏", "img_top": "閨"}
    assert merge_extra_cand("閏聞", c) == "閏聞閨"          # 库前3去重；第4个不并入


def test_extra_cand_none_keeps_base():
    assert merge_extra_cand("己已巳", {}) == "己已巳"
    assert merge_extra_cand("己已", {"lib_top": "□〓"}) == "己已"
