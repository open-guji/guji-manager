"""结案口径（GM4 12-22）：doc.settle_hold 的卡不算『等用户看』，单列；旧数据没有该字段结果不变。"""
from guji_manager import pending_stats as P


def _row(hold=""):
    return {"vol": "001", "cell": "1:1:1", "u": 1, "big": "A", "sub": "A1", "key": "", "owner": "", "fix": "", "conc": "", "cause": "",
            "pending_reason": "unknown", "detail": "", "reason_kind": "", "src": "", "seg_resid": "", "kind": "body", "ref": "", "top": "",
            "tok": "", "wenyi": "", "slim": False, "hold": hold}


def test_hold_split_out():
    s = P.summarize([_row(), _row("seg_defect"), _row("unrec"), _row("seg_defect")], {"001": {"cells": []}}, {})
    assert s["n"] == 1 and s["n_hold"] == 3 and s["by_hold"] == {"seg_defect": 2, "unrec": 1}


def test_no_field_unchanged():
    r = _row(); r.pop("hold")
    s = P.summarize([r, dict(r)], {"001": {"cells": []}}, {})
    assert s["n"] == 2 and s["n_hold"] == 0
