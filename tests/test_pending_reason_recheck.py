"""12-05：复审条目（recheck=true）没写 pending_reason 时，统计按 recheck 记，不记 unknown（全唐文 R7 55 格漏记里 33 条）；pending add --recheck 以后会写原因码。"""
from guji_manager import pending_stats as ps


def test_recheck_without_reason_counts_as_recheck():
    lists = {"001": {"cells": [{"cell": "1:1:1", "recheck": True, "note": "网站精校意见"},
                               {"cell": "1:1:2", "pending_reason": "hard_pair"},
                               {"cell": "1:1:3"}]}}
    got = {r["cell"]: r["pending_reason"] for r in ps.analyse(lists, {})}
    assert got == {"1:1:1": "recheck", "1:1:2": "hard_pair", "1:1:3": "unknown"}
