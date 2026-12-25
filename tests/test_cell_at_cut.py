"""cell at 认备选切法：这一列用备选就拿 alt_columns 的框核 cord 框，否则 columns；两份都对不上报「核不上」，不猜。"""
import json

from guji_manager import cell_at as C

W = 1000


def _loader(boxes):
    def load(bid, vol, kind):
        if kind == "char":
            return {"u_max": 9, "pages": [{"page": 7, "columns": [{"col": c, "cells": [{"a": a, "c": ch, "u": u}]}
                                                                    for c, (a, ch, u) in enumerate((("7:1:1", "甲", 1), ("7:2:1", "乙", 2)), 1)]}]}
        return {"pages": [{"page": 7, "image": {"width": W, "sha256": "abc"}, "producers": {"cv": {"rev": "r1"}},
                           "cells": [{"a": a, "box": b} for a, b in boxes.items()]}]}
    return load


def _x(b):          # 产物框 [x0,y0,x1,y1]（x 从左）→ cord 框 [x,y,w,h]（x 以页宽右缘起算）
    return [W - b[2], b[1], b[2] - b[0], b[3] - b[1]]


def _prod(tmp, alt_cols):
    d = tmp / "1"
    (d / "cell_shrink").mkdir(parents=True)
    (d / "char_decide").mkdir()
    ch = lambda col, b: {"col": col, "chars": [{"slot": 1, "sub": None, "bbox_page": b}]}
    ci = {"columns": [ch(1, [100, 0, 200, 100]), ch(2, [300, 0, 400, 100])],
          "alt_columns": [ch(1, [110, 400, 210, 500]), ch(2, [310, 400, 410, 500])]}
    (d / "cell_shrink" / "p0007.json").write_text(json.dumps({"cell_shrink": {"char_index": ci}}), encoding="utf-8")
    (d / "char_decide" / "p0007.json").write_text(json.dumps({"char_decide": {"columns": [], "alt_cols": alt_cols}}), encoding="utf-8")
    return tmp


def _vol(tmp, cord, alt_cols=None):
    v = C.Vol("b", "1", _loader(cord))
    v.products = C._prod_dir(_prod(tmp, alt_cols or {}), "1")
    return v


def test_alt_column_uses_alt_box(tmp_path):
    v = _vol(tmp_path, {"7:1:1": _x([110, 400, 210, 500]), "7:2:1": _x([300, 0, 400, 100])}, {"1": "a1"})
    r1, r2 = C.locate(v, 1), C.locate(v, 2)
    assert (r1["结论"], r1["切法"]) == ("一致", "备选")
    assert (r2["结论"], r2["切法"]) == ("一致", "主")


def test_neither_cut_matches_is_error(tmp_path):
    v = _vol(tmp_path, {"7:1:1": _x([500, 700, 600, 800]), "7:2:1": _x([300, 0, 400, 100])}, {"1": "a1"})
    r = C.locate(v, 1)
    assert r["结论"] == "错误" and r["切法"] == "核不上" and "不猜" in r["原因"]


def test_alt_column_but_text_follows_main_box_is_reported_as_main(tmp_path):
    v = _vol(tmp_path, {"7:1:1": _x([100, 0, 200, 100]), "7:2:1": _x([300, 0, 400, 100])}, {"1": "a1"})
    assert C.locate(v, 1)["切法"] == "主"


def test_without_products_cut_is_unchecked(tmp_path):
    v = C.Vol("b", "1", _loader({"7:1:1": _x([100, 0, 200, 100]), "7:2:1": _x([300, 0, 400, 100])}))
    r = C.locate(v, 1)
    assert r["结论"] == "一致" and r["切法"] == "未核"


def test_negative_slot_address_is_accepted(tmp_path):
    """列首补插的格号是负数（后汉书 19:8:-1a），不能在解析格号时报错退出。"""
    v = _vol(tmp_path, {"7:1:-1a": _x([100, 0, 200, 100])})
    cut, why = C.which_cut(v, "7:1:-1a", v.box["7:1:-1a"])
    assert cut == "核不上" and "不猜" in why
