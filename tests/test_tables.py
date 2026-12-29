"""表格落库与换包保表（tables.py）：u 继承、正文列取舍、空列、制表符、carry。"""
import copy

import pytest

from guji_manager import tables as T
from guji_manager.formats.guji_char_cord import CHAR_SCHEMA_URL_V09, char_schema_for, check, validate

CANVAS = {"id": "x", "seq": "0005", "width": 1000, "height": 1000}


def col(n, text, page=5, u0=None, **kw):
    cells = [{"a": f"{page}:{n}:{i}", **({"u": u0 + i} if u0 is not None else {}), "c": c} for i, c in enumerate(text, 1)]
    return {"col": n, **kw, "cells": cells}


def tcol(s, k, ln, text):
    return col(1000000 + s * 10000 + k * 100 + ln, text, kind="table", tab=1, pos=[s, k, ln])


def box_of(a):
    """表格在右半（x 500 起），正文第 5 列在左边。"""
    _p, c, i = (int(x) for x in a.split(":"))
    if c < 1000000:
        return [900 - 100 * c, 40 * i, 60, 38]
    s, k, ln = c // 10000 % 100, c // 100 % 100, c % 100
    return [960 - 150 * s - 40 * ln, 300 * (k - 1) + 40 * i, 36, 38]


def cord_page(columns, page=5, tables=True):
    return {"page": page, "canvas": CANVAS, "cells": [{"a": x["a"], "box": box_of(x["a"])} for c in columns for x in c["cells"]],
            **({"tables": [{"tab": 1, "box": [500, 0, 500, 900], "cells": [{"at": [s, k], "box": [960 - 150 * s, 300 * (k - 1), 140, 290]}
                                                                          for s in (1, 2) for k in (1, 2)]}]} if tables else {})}


def book():
    cols = [col(1, "", kind="blank"), col(2, "", kind="blank"), col(5, "張夫子", u0=0)]
    char = {"$schema": "https://open-guji.org/schema/char/v0.6.json", "version": "0.1.0", "book_id": "b", "volume": 8, "u_max": 3,
            "pages": [{"page": 5, "columns": cols}]}
    cp = cord_page(cols, tables=False)
    cp["columns"] = [{"col": 1, "kind": "body", "box": [800, 0, 90, 900]}, {"col": 2, "kind": "body", "box": [700, 0, 90, 900]},
                     {"col": 5, "kind": "body", "box": [380, 0, 90, 900]}]
    cord = {"$schema": "https://open-guji.org/schema/cord/v0.1.json", "book_id": "b", "volume": 8, "pages": [cp]}
    return char, cord


def pack(words=("周公", "初封")):
    cols = [tcol(1, 1, 1, words[0]), tcol(1, 1, 2, ""), tcol(1, 1, 3, words[1]), tcol(2, 2, 1, "伯禽"), col(5, "張夫子曰")]
    char = {"$schema": T.CHAR_V09, "book_id": "b", "volume": 8, "tables": [{"id": "t08-1", "parts": [{"page": 5}]}],
            "pages": [{"page": 5, "columns": cols, "tables": [{"tab": 1, "size": [2, 2]}]}]}
    return char, {"$schema": T.CORD_V05, "book_id": "b", "volume": 8, "pages": [cord_page(cols)]}


def landed():
    char, cord = book()
    return char, cord, T.merge_pack(char, cord, *pack(), floor=10)


def us(char):
    return {x["a"]: x["u"] for pg in char["pages"] for c in pg["columns"] for x in c["cells"]}


def test_first_land():
    char, cord, rep = landed()
    assert [c["col"] for c in char["pages"][0]["columns"]] == [1010101, 1010102, 1010103, 1020201, 5]      # 空列让位，表在正文右边
    assert [us(char)[a] for a in ("5:1010101:1", "5:1010103:2", "5:1020201:2")] == [11, 14, 16]             # 从账的下限往上发
    assert char["u_max"] == 16 and rep["u_new"] == [11, 16] and rep["body_kept"] == ["5:5"]
    assert "".join(x["c"] for x in char["pages"][0]["columns"][-1]["cells"]) == "張夫子"                    # 正文以书文为准
    assert [c["col"] for c in cord["pages"][0]["columns"]] == [5]
    assert char["$schema"] == char_schema_for(char) == CHAR_SCHEMA_URL_V09
    assert check(char, cord) == [] and validate(char, "char") == [] and validate(cord, "cord") == []


def test_reland_keeps_u():
    char, cord, _ = landed()
    before = us(char)
    rep = T.merge_pack(char, cord, *pack(("周旦", "初")), floor=0)
    after = us(char)
    assert after["5:1010101:2"] == before["5:1010101:2"]                     # 改字不换号
    assert rep["new"] == 0 and char["u_max"] == 16
    assert char["u_retired"] == [{"u": before["5:1010103:2"], "gone": True}]  # 少了的字作废
    assert check(char, cord) == []


def test_reland_with_renamed_table_replaces_old():
    """一张表拆开、改了 id：旧表的块全归了新表，旧表去掉；别的表不动。"""
    char, cord, _ = landed()
    char["tables"].append({"id": "t08-9", "parts": [{"page": 5}, {"page": 6}]})        # 只有一部分被收走的不动
    p, k = pack()
    p["tables"] = [{"id": "t08-1-1", "group": "t08-1", "parts": [{"page": 5, "tab": 1}]}]
    rep = T.merge_pack(char, cord, p, k, floor=0)
    assert rep["tables_dropped"] == ["t08-1"] and rep["new"] == 0
    assert {t["id"] for t in char["tables"]} == {"t08-1-1", "t08-9"}


def test_missing_body_column_added_only_with_boxes():
    char, cord = book()
    char["pages"][0]["columns"].pop()
    cord["pages"][0]["cells"] = []
    c2, k2 = copy.deepcopy(char), copy.deepcopy(cord)
    p, k = pack()
    assert T.merge_pack(char, cord, p, k, floor=0)["body_added"] == ["5:5"]
    assert check(char, cord) == []
    k["pages"][0]["cells"] = [x for x in k["pages"][0]["cells"] if not x["a"].startswith("5:5:")]
    assert T.merge_pack(c2, k2, p, k, floor=0)["body_nobox"] == ["5:5"]


@pytest.mark.parametrize("break_it", [
    lambda p, k: p.update(volume=9),
    lambda p, k: k["pages"][0].update(canvas={**CANVAS, "width": 999}),
    lambda p, k: k["pages"][0]["cells"].pop(0),
    lambda p, k: p["pages"][0].pop("tables"),
])
def test_bad_pack_refused(break_it):
    char, cord = book()
    p, k = pack()
    break_it(p, k)
    with pytest.raises(T.TableError):
        T.merge_pack(char, cord, p, k, floor=0)


def test_put_tabs():
    char, _cord, _ = landed()
    u = us(char)
    want = [{"mark": "\t", "kind": "tab", "pos": "after", "anchor": "5:1010101:2", "u": u["5:1010101:2"], "pre_char": "公"}]
    old = {"kind": "tab", "mark": "\t", "pos": "after", "anchor": "5:1020201:1", "u": u["5:1020201:1"], "pre_char": "伯"}
    pt = lambda a, m, kind="point": {"mark": m, "kind": kind, "pos": "after", "anchor": a, "u": u[a]}      # noqa: E731
    punct = {"$schema": "x/v0.4", "punctuations": [pt("5:1010101:2", "，"), pt("5:1010101:2", "\n\n", "break"), old, pt("5:5:3", "。")]}
    assert T.put_tabs(punct, char, want, [], [5]) == (1, 1)
    assert [p["mark"] for p in punct["punctuations"]] == ["，", "\t", "\n\n", "。"] and punct["$schema"].endswith("punct/v0.5.json")
    punct["punctuations"].append(old)
    assert T.put_tabs(punct, char, want, [(5, 1, (2, 2))], [5]) == (1, 1)     # 算法拿不准的格：人加的照留
    assert old in punct["punctuations"]


def test_carry_through_swap():
    old, old_cord, _ = landed()
    new, new_cord = book()                                                    # 新包：没有表格，占位空列又回来了，表格 u 被记成没导出
    new["pages"][0]["columns"][-1]["cells"][0]["c"] = "章"
    new.update(u_max=20, u_retired=[{"u": 11, "gone": True}, {"u": 2, "gone": True}])
    pages = T.carry_char(old, new)
    T.carry_cord(old_cord, new_cord, new, pages)
    assert pages == {5: False}
    assert [c["col"] for c in new["pages"][0]["columns"]] == [1010101, 1010102, 1010103, 1020201, 5]
    assert new["pages"][0]["columns"][-1]["cells"][0]["c"] == "章" and new["u_max"] == 20
    assert new["u_retired"] == [{"u": 2, "gone": True}] and new["tables"] == old["tables"]
    assert check(new, new_cord) == [] and validate(new_cord, "cord") == []
    again = copy.deepcopy(new)
    T.carry_char(old, again)
    assert again == new                                                       # 再带一次不变


def test_carry_page_missing_or_body_gone_keeps_whole_page():
    old, old_cord, _ = landed()
    for pages in ([], [{"page": 5, "columns": []}]):
        new = {"$schema": "x", "u_max": 3, "pages": copy.deepcopy(pages)}
        nc = {"$schema": "x", "pages": [dict(cord_page([], tables=False)) for _ in pages]}
        got = T.carry_char(old, new)
        T.carry_cord(old_cord, nc, new, got)
        assert got == {5: True} and new["pages"] == old["pages"] and nc["pages"] == old_cord["pages"]


def test_carry_refuses_foreign_table_cells_and_u_clash():
    old, _oc, _ = landed()
    new, _ = book()
    new["pages"][0]["columns"].append(col(1010201, "天", u0=30))
    with pytest.raises(T.TableError):
        T.carry_char(old, new)
    new, _ = book()
    new["pages"][0]["columns"][-1]["cells"][0]["u"] = 11
    with pytest.raises(T.TableError):
        T.carry_char(old, new)


def test_no_table_is_untouched():
    old, _ = book()
    new, _ = book()
    want = copy.deepcopy(new)
    assert T.carry_char(old, new) == {} and new == want


def test_break_added_when_a_heading_follows_a_new_body_column():
    c = lambda n, t, u0: {"col": n, "cells": [{"a": f"{u0}:{n}:{i}", "u": u0 * 100 + n * 10 + i, "c": x} for i, x in enumerate(t, 1)]}      # noqa: E731
    char = {"pages": [{"page": 1, "columns": [c(1, "表末", 1)]}, {"page": 2, "columns": [c(1, "考證", 2)]}]}
    punct = {"punctuations": [{"mark": "#", "kind": "heading", "pos": "before", "anchor": "2:1:1"}]}
    assert T.put_breaks(punct, char, []) == []
    assert T.put_breaks(punct, char, ["1:1"]) == ["1:1:2"]
    assert [p["kind"] for p in punct["punctuations"]] == ["break", "heading"] and punct["punctuations"][0]["pre_char"] == "末"
    assert T.put_breaks(punct, char, ["1:1"]) == []
    char["pages"][0]["columns"][0]["kind"] = "table"
    punct["punctuations"].pop(0)
    assert T.put_breaks(punct, char, []) == ["1:1:2"]      # 标题紧接在表格后面


def test_put_marks_only_fills_unpunctuated_body_columns():
    c = lambda col, cs, p, **k: {"col": col, **k, "cells": [{"a": f"{p}:{col}:{i + 1}", "c": ch, "u": 100 * p + 10 * col + i} for i, ch in enumerate(cs)]}  # noqa: E731
    char = {"pages": [{"page": 1, "columns": [c(1, "已點", 1), c(2, "曰是也", 1), c(3, "表", 1, kind="table")]}, {"page": 2, "columns": [c(1, "考證", 2)]}]}
    punct = {"punctuations": [{"mark": "，", "kind": "point", "pos": "after", "anchor": "1:1:1"}, {"mark": "\n\n", "kind": "break", "pos": "after", "anchor": "1:2:3"},
                              {"mark": "#", "kind": "heading", "pos": "before", "anchor": "2:1:1"}]}
    ms = [{"anchor": "1:1:2", "mark": "。"}, {"anchor": "1:2:1", "mark": "："}, {"anchor": "1:2:2", "mark": "「", "pos": "before"},
          {"anchor": "1:2:3", "mark": "。"}, {"anchor": "1:2:3", "mark": "」"}, {"anchor": "1:3:1", "mark": "。"}]
    assert T.put_marks(punct, char, ms) == ["1:2:1", "1:2:2", "1:2:3", "1:2:3"]
    assert "".join(p["mark"] for p in punct["punctuations"]) == "，：「。」\n\n#"
    assert T.put_marks(punct, char, ms) == []
    with pytest.raises(T.TableError):
        T.put_marks(punct, char, [{"anchor": "9:9:9", "mark": "。"}])
