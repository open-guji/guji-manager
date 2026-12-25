"""统一取格 cell at／cell gap（GM2 12-24）：按 u 取现址，核不上报错，不取邻格。"""
from guji_manager import cell_at as C


def _loader(bid, vol, kind):
    if kind == "char":
        return {"u_max": 100, "u_retired": [{"u": 9, "into": 8}, {"u": 22, "gone": True}],
                "pages": [{"page": 37, "columns": [{"col": 8, "cells": [
                    {"a": "37:8:1", "c": "前", "u": 31}, {"a": "37:8:2", "c": "漢", "u": 32}, {"a": "37:8:3", "c": "書", "u": 33},
                    {"a": "37:8:4", "c": "敘", "u": 5}]}]}]}      # u5 是后来插进来的字，号小地址大
    return {"pages": [{"page": 37, "image": {"sha256": "abcd1234"}, "producers": {"cv": {"rev": "rev1"}},
                       "cells": [{"a": "37:8:1", "box": [1, 2, 3, 4]}, {"a": "37:8:2", "box": [5, 6, 7, 8]}, {"a": "37:8:4", "box": [9, 9, 9, 9]}]}]}


def test_at_ok_and_every_failure_reason():
    rows = [{"书": "汉书", "册": "1", "u": "32"}, {"书": "汉书", "册": "1", "u": "9"}, {"书": "汉书", "册": "1", "u": "22"},
            {"书": "汉书", "册": "1", "u": "999"}, {"书": "汉书", "册": "1", "u": "50"}, {"书": "汉书", "册": "1", "u": "33"}]
    r = C.resolve_rows(rows, _loader)
    assert (r[0]["结论"], r[0]["现址"], r[0]["现书文字"], r[0]["框x"], r[0]["source_rev"]) == ("一致", "37:8:2", "漢", 5, "rev1")
    assert "并入 u8" in r[1]["原因"] and "gone" in r[2]["原因"] and "u_max" in r[3]["原因"] and "没有这个 u" in r[4]["原因"]
    assert r[5]["结论"] == "错误" and "没有框" in r[5]["原因"]            # u33 有址没框，不许取邻格的框
    assert all(x["现址"] == "" for x in r[1:5])


def test_old_address_needs_source_rev_and_inserted_column_flagged():
    r = C.resolve_rows([{"书": "汉书", "册": "1", "页:列:格": "37:8:2"},
                        {"书": "汉书", "册": "1", "页:列:格": "37:8:2", "source_rev": "old"},
                        {"书": "汉书", "册": "1", "页:列:格": "37:8:2", "source_rev": "rev1"},
                        {"书": "汉书", "册": "1", "u": "5", "页:列:格": "37:8:3"}], _loader)
    assert "必须带 source_rev" in r[0]["原因"] and "不同" in r[1]["原因"]
    assert (r[2]["结论"], r[2]["u"], r[2]["现址"]) == ("一致", 32, "37:8:2")
    assert r[3]["结论"] == "旧址已变" and r[3]["现址"] == "37:8:4"        # 插字列：旧地址现在是另一个 u


def test_gap_needs_both_sides_to_verify():
    r = C.resolve_gaps([{"book": "汉书", "vol": "1", "prev_u": "32", "prev_addr": "37:8:2", "next_u": "5", "next_addr": "37:8:4", "missing_n": "3"},
                        {"book": "汉书", "vol": "1", "prev_u": "32", "next_u": "999"},
                        {"book": "汉书", "vol": "1", "next_u": "32"}, {"book": "汉书", "vol": "1"}], _loader)
    assert r[0]["结论"] == "一致" and r[0]["next_现址"] == "37:8:4" and "不作落字依据" in r[0]["用途"]
    assert r[1]["结论"] == "错误" and r[1]["原因"].startswith("next：")
    assert r[2]["结论"] == "一致" and r[2]["prev_现址"] == ""                 # 册首缺口：只核后一侧
    assert r[3]["结论"] == "错误"
