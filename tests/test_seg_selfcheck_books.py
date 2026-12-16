from guji_manager.review import seg_defect as sd


def test_wenyuange_books_use_shiji_mouth():
    """文渊阁写本各册同用史記口径：没登记会退回殿本口径，长笔伸出格全报成 CLIP、框线判带框（12-15）。"""
    for bid in ("988g89tszv", "988g25ri0x", "988g44mdch", "988g3f0wsu"):
        o = sd.book_opts(bid)
        assert o and o["clip_edge_ink"] == 0.2 and o["frame"] is False and o["enabled"] is False
    assert sd.book_opts("96mid1ogzk")["frame"] is True   # 殿本不变
