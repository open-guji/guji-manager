"""根治口径：recheck 是布尔旗标（recheck=True），不再污染 pending_reason；缺 pending_reason 的条目在统计里报 unknown，并单独输出 recheck/recheck_origin 列。"""
from guji_manager import pending_stats as ps


def test_recheck_is_orthogonal_to_pending_reason():
    lists = {"001": {"cells": [
        {"cell": "1:1:1", "recheck": True, "recheck_origin": "special_ask", "note": "网站精校意见"},
        {"cell": "1:1:2", "pending_reason": "hard_pair"},
        {"cell": "1:1:3"},
    ]}}
    rows = {r["cell"]: r for r in ps.analyse(lists, {})}
    assert {k: v["pending_reason"] for k, v in rows.items()} == {
        "1:1:1": "unknown",
        "1:1:2": "hard_pair",
        "1:1:3": "unknown",
    }
    assert rows["1:1:1"]["recheck"] is True
    assert rows["1:1:1"]["recheck_origin"] == "special_ask"
    assert rows["1:1:2"]["recheck"] is False
    assert rows["1:1:3"]["recheck"] is False
