"""12-05：analyse 不按 review=="human" 滤掉格——review 只表示走人审路径，待审数要和网站 cells 一致（史記 16 vs 4）。"""
from guji_manager import pending_stats as ps


def _cell(cell, review):
    return {"cell": cell, "review": review, "pending_reason": "hard_pair", "ref": {"c": "曰"}}


def test_review_human_cells_are_counted():
    lists = {"001": {"cells": [_cell("1:1:1", "pending"), _cell("1:1:2", "human"), _cell("1:1:3", "human")]}}
    rows = ps.analyse(lists, {})
    assert [r["cell"] for r in rows] == ["1:1:1", "1:1:2", "1:1:3"]
    assert ps.summarize(rows, lists, {})["n"] == 3
