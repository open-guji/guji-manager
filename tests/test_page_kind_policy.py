from guji_manager import page_kind_policy as K
from guji_manager.swap import booktext as B


def _char(cells):
    return {"pages": [{"page": 1, "columns": [{"cells": [{"a": a, "u": i, "c": c} for i, (a, c) in enumerate(cells)]}]}]}


CFG = {"page_kinds": {"guanxian": [1, "3-4"], "juanti": ["9"], "table": ["6-8"]}}


def test_blank_pages_by_kind_not_by_book():
    assert K.blank_pages(CFG) == {1: "guanxian", 3: "guanxian", 4: "guanxian", 9: "juanti"}   # table 不在规则里
    assert K.blank_pages({}) == {} and K.blank_pages(None) == {}


def test_blank_new_cells_by_page_kind():
    ch = {"pages": [{"page": 1, "columns": [{"cells": [{"a": "1:1:1", "u": 1, "c": "詳"}, {"a": "1:1:2", "u": 2, "c": "校"}, {"a": "1:1:3", "u": 3, "c": "□"}]}]},
                    {"page": 2, "columns": [{"cells": [{"a": "2:1:1", "u": 4, "c": "天"}]}]}]}
    rows = [{"new": "1:1:1", "kind": "新增"}, {"new": "1:1:2", "kind": "新增"}, {"new": "1:1:3", "kind": "新增"}, {"new": "2:1:1", "kind": "新增"}]
    hit, _ = B.blank_new_cells_by_page_kind(ch, rows, {"1:1:2": "校"}, "x", cfg=CFG)
    cs = {x["a"]: x["c"] for pg in ch["pages"] for col in pg["columns"] for x in col["cells"]}
    assert hit == [("1:1:1", "詳", "guanxian")]
    assert cs == {"1:1:1": "□", "1:1:2": "校", "1:1:3": "□", "2:1:1": "天"}   # 受保护格、非该页型页、本来就 □ 的都不动
    assert rows[0]["nc"] == "□"


def test_existing_cells_untouched():
    ch = {"pages": [{"page": 1, "columns": [{"cells": [{"a": "1:1:1", "u": 1, "c": "詳"}]}]}]}
    hit, _ = B.blank_new_cells_by_page_kind(ch, [{"new": "1:1:1", "kind": "同格"}], {}, "x", cfg=CFG)
    assert hit == [] and ch["pages"][0]["columns"][0]["cells"][0]["c"] == "詳"
