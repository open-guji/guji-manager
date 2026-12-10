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


def test_dict_alt_cols_picks_alt_id(tmp_path):
    """cv #2402：收尾 alt_cols 记 {列: alt_id}（落盘键是串）时按号取那一份；page_alt_cols 带 ids。"""
    import json
    from guji_manager.alt_cut import alt_cols_map, page_alt_cols
    a1 = _col(2, ["x:2:1"], origin="col_slots")
    a2 = _col(2, ["x:2:1", "x:2:2", "x:2:3"], alt_id="a2")
    ci = {"columns": [_col(2, ["x:2:1", "x:2:2"]), _col(3, ["x:3:1"])], "alt_columns": [a1, a2]}
    assert pick_columns(ci, alt_cols={"2": "a2"})[0] is a2
    assert pick_columns(ci, alt_cols={2: "a1"})[0] is a1
    assert pick_columns(ci, alt_cols=[2])[0] is a1
    assert alt_cols_map({"4": "a3", "5": None}) == {4: "a3", 5: "a1"}
    d = tmp_path / "char_decide"
    d.mkdir()
    (d / "p0007.json").write_text(json.dumps({"char_decide": {"alt_cols": {"2": "a2"}}}), encoding="utf-8")
    got = page_alt_cols(tmp_path, 7)
    assert got == {2} and got.ids == {2: "a2"}
    assert pick_columns(ci, got)[0] is a2


def test_align_for_seed_alt_more():
    """cv #2402：alt_cols 选了 a2 的列读 align_ref alt_more[a2].draft 的坐标对位；a1 的列照旧读 alt_draft。"""
    from guji_manager.review.reasons import align_for_seed
    align = {"chars": [{"id": "v:1:6:1"}, {"id": "v:1:5:1"}, {"id": "v:1:4:1"}],
             "coord": [{"id": "v:1:6:1", "ref_char": "甲"}, {"id": "v:1:4:1", "ref_char": "丁"}],
             "alt_draft": {"coord": [{"id": "v:1:6:1", "ref_char": "乙"}, {"id": "v:1:5:1", "ref_char": "戊"}]},
             "alt_more": {"a2": {"cand": [5], "draft": {"coord": [{"id": "v:1:5:1", "ref_char": "丙"},
                                                                  {"id": "v:1:6:1", "ref_char": "庚"}]}}}}
    got = align_for_seed({"alt_cols": {"6": "a1", "5": "a2"}}, align)
    assert [c["id"] for c in got["chars"]] == ["v:1:4:1"]
    assert {c["id"]: c["ref_char"] for c in got["coord"]} == {"v:1:4:1": "丁", "v:1:6:1": "乙", "v:1:5:1": "丙"}


def test_align_ref_alt_dict_readers(tmp_path):
    """alt_cut.align_ref_alt：备选列的参校字读 alt_draft.chars（collect／ruling_hits／crop 等 dict 读者共用，12-10）。"""
    import json
    from guji_manager.alt_cut import align_ref_alt
    ar = {"anchored": True, "chars": [{"id": "v:1:1:1", "col": 1, "align_char": "茯"}, {"id": "v:1:1:2", "col": 1, "align_char": "苓"},
                                      {"id": "v:1:2:1", "col": 2, "align_char": "乙"}],
          "alt_draft": {"chars": [{"id": "v:1:1:1", "col": 1, "align_char": "豚"}, {"id": "v:1:1:2", "col": 1, "align_char": "茯"}]}}
    (tmp_path / "align_ref").mkdir()
    (tmp_path / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": ar}), encoding="utf-8")
    assert {c["id"]: c["align_char"] for c in align_ref_alt(tmp_path, "p0001.json")["chars"]}["v:1:1:2"] == "苓"   # 没换备选
    d = tmp_path / "char_decide"
    d.mkdir()
    (d / "p0001.json").write_text(json.dumps({"char_decide": {"alt_cols": [1]}}), encoding="utf-8")
    got = {c["id"]: c["align_char"] for c in align_ref_alt(tmp_path, "p0001.json")["chars"]}
    assert got == {"v:1:2:1": "乙", "v:1:1:1": "豚", "v:1:1:2": "茯"}
