from guji_manager.review import item_frame as F


S1 = "1" * 64 + "+" + "2" * 64
S_ALT = "a" * 64 + "@alt6,12+" + "b" * 64


def _idx(*a):
    return lambda b, p: ({(3, 4, ""): ([10, 20, 30, 40], "c"), (3, 5, "a"): ([1, 2, 3, 4.456], "c")}, S1)


def test_by_u_not_by_cell():
    miss = []
    # u7 现在挂在 v:12:3:5a（重切后），不是判字当时的格号
    # 夹注格（a/b）用同一版的收紧字框；没有收紧框就不写、记 miss
    fr = F.frame_of_u("v", 7, cell_of=lambda u, b: "v:12:3:5a", index_of=lambda b, p: ({(3, 5, "a"): ([1, 2, 3, 4.456], "c")}, S1, None, {(3, 5, "a"): [1.5, 2.5, 2.5, 3.5]}), miss=miss)
    assert fr == {"space": F.SPACE, "bbox": [1.5, 2.5, 2.5, 3.5], "cells_sha": S1, "by": "u"} and not miss
    assert F.frame_of_u("v", 7, cell_of=lambda u, b: "v:12:3:5a", index_of=_idx(), miss=miss) is None and "收紧框" in miss[0]
    fr = F.frame_of_u("v", 7, cell_of=lambda u, b: "v:12:3:4", index_of=_idx(), miss=[])          # 正文格仍是切分格框
    assert fr["bbox"] == [10.0, 20.0, 30.0, 40.0]


def test_stack_cell_uses_whole_cell():
    assert F.frame_of_u("v", 1, cell_of=lambda u, b: "v:12:3:4.1", index_of=_idx())["bbox"] == [10.0, 20.0, 30.0, 40.0]


def test_missing_u_no_guess():
    def co(u, b):
        raise KeyError("账里没有")
    miss = []
    assert F.frame_of_u("v", 9, cell_of=co, index_of=_idx(), miss=miss) is None and "u9" in miss[0]


def test_no_product_or_cell_absent():
    miss = []
    assert F.frame_of_u("v", 1, cell_of=lambda u, b: "v:12:3:9", index_of=_idx(), miss=miss) is None
    assert F.frame_of_u("v", 1, cell_of=lambda u, b: "v:12:3:4", index_of=lambda b, p: ({}, None), miss=miss) is None
    assert len(miss) == 2


def test_memo_one_lookup_per_page():
    n = []
    memo = {}
    for u, c in ((1, "v:12:3:4"), (2, "v:12:3:5a")):
        F.frame_of_u("v", u, memo, cell_of=lambda uu, b, c=c: c, index_of=lambda b, p: (n.append(1), _idx()(b, p))[1])
    assert len(n) == 1


def test_wh_and_web_sha():
    idx = lambda b, p: ({(3, 4, ""): ([10, 20, 30, 40], "c")}, S_ALT, [2532, 4084])
    fr = F.frame_of_u("v", 1, cell_of=lambda u, b: "v:12:3:4", index_of=idx)
    assert fr["wh"] == [2532, 4084] and fr["cells_sha"] == S_ALT and F.has_alt(fr["cells_sha"])
    long = "a" * 64 + "@alt" + ",".join(map(str, range(1, 60))) + "+" + "b" * 64
    w = F.web_sha(long)
    assert len(w) <= 137 and "@alt" in w and w.endswith("+" + "b" * 64) and F.web_sha(long) == w and F.web_sha("short") == "short"


def test_frame_has_cord_xywh_page_img_sha_and_source_rev():
    """GM4 落字前比对要的：cord 同一套坐标（左上原点）的 xywh、页图 sha、source_rev；页状态戳另存（GM2 12-24）。"""
    idx = lambda b, p: ({(3, 4, ""): ([10, 20, 30, 40], "c")}, S1, [100, 200], {})
    fr = F.frame_of_u("v", 7, cell_of=lambda u, b: "v:12:3:4", index_of=idx,
                      meta_of=lambda b, p: {"page_img_sha": "img9", "source_rev": 2})
    assert fr["bbox"] == [10.0, 20.0, 30.0, 40.0] and fr["wh"] == [100, 200]
    assert fr["xywh"] == [70.0, 20.0, 20.0, 20.0] and fr["xywh_space"] == "cord_page_px@top-left"
    assert fr["cells_sha"] == S1 and fr["page_img_sha"] == "img9" and fr["source_rev"] == 2
    fr2 = F.frame_of_u("v", 7, cell_of=lambda u, b: "v:12:3:4", index_of=idx, meta_of=lambda b, p: {})
    assert "page_img_sha" not in fr2 and "source_rev" not in fr2
