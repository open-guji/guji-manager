"""alt_cut.pick_columns：一列多份备选（cv row_segment `alt_k`）只认 a1。"""
from guji_manager.alt_cut import pick_columns


def _col(col, ids, **kw):
    return {"col": col, "chars": [{"id": i} for i in ids], **kw}


def test_old_products_unchanged():
    ci = {"columns": [_col(1, ["x:1:1"]), _col(2, ["x:2:1"])], "alt_columns": [_col(2, ["x:2:1", "x:2:2"])]}
    out = pick_columns(ci, alt_cols={2})
    assert out[1]["chars"][1]["id"] == "x:2:2"


def test_multi_alt_takes_a1():
    a1 = _col(2, ["x:2:1"], alt_id="a1", origin="col_slots")
    a2 = _col(2, ["x:2:1", "x:2:2", "x:2:3"], alt_id="a2", origin="n+1")
    ci = {"columns": [_col(2, ["x:2:1", "x:2:2"])], "alt_columns": [a1, a2]}
    assert pick_columns(ci, alt_cols={2})[0] is a1
    # a2 排在前面也只认 a1
    ci["alt_columns"] = [a2, a1]
    assert pick_columns(ci, alt_cols={2})[0] is a1
    # 只有 a2（没有 a1）的列不当备选
    ci["alt_columns"] = [a2]
    assert pick_columns(ci, alt_cols={2})[0]["chars"][0]["id"] == "x:2:1" and len(pick_columns(ci, alt_cols={2})[0]["chars"]) == 2
