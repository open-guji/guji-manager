from guji_manager.ops.blank_cards import launch_uncovered


def _doc(cells):
    return {"pages": [{"page": 3, "columns": [{"cells": cells}]}]}


def test_uncovered_blank_listed():
    d = _doc([{"a": "3:1:1", "c": "□", "u": 1}, {"a": "3:1:2", "c": "字", "u": 2}, {"a": "3:1:3", "c": "□", "u": 3}, {"a": "3:1:4", "c": "□", "u": 4, "fig": "x"}])
    r = launch_uncovered(d, ["汉书:3:1:1"])
    assert [x["cell"] for x in r] == ["3:1:3"]          # 3:1:1 在名单里；有字不算；fig 标记不算


def test_all_covered():
    assert launch_uncovered(_doc([{"a": "3:1:1", "c": "□", "u": 1}]), ["3:1:1"]) == []
