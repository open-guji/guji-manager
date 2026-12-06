"""pending-stats「ai 级无字」栏（AI 判无字 basis=ai_nochar，#1959）：单列计数，不进待审数、n_net。"""
import json
import sqlite3

import guji_manager.pending_stats as ps


def _row(vol, cell):
    return {"vol": vol, "cell": cell, "big": "Z", "sub": "Z1", "key": "k", "owner": "", "fix": "", "conc": "零散",
            "cause": "", "pending_reason": "unknown", "slim": False, "kind": "body", "wenyi": ""}


def test_load_ai_nochar_filters_and_dedups():
    con = sqlite3.connect(":memory:")
    con.execute("create table events (id, ws, stream, kind, u, target, payload)")

    def ev(i, u, key, v="nochar_ack", level="ai", basis="ai_nochar", ws="w", kind="confirm", unit="cell"):
        p = {"v": v, "level": level, "channel": "llm"}
        if basis:
            p["basis"] = basis
        con.execute("insert into events values (?,?,?,?,?,?,?)",
                    (i, ws, "events", kind, u, json.dumps({"unit": unit, "key": key}), json.dumps(p)))

    ev("a", 1, "01:2:3:4")
    ev("b", 1, "01:2:3:4")                       # 同 u 重复
    ev("c", None, "02:1:1:2")                    # 无 u 按格号
    ev("d", 2, "02:1:1:3")
    ev("e", 3, "02:1:1:4", level="human", basis=None)   # 人在网站点的无字：不算
    ev("f", 4, "02:1:1:5", basis=None)           # 没有 basis 的 AI nochar_ack：不算
    ev("g", 5, "02:1:1:6", v="ok")               # 普通 AI 放行：不算
    ev("h", 6, "02:1:1:7", ws="x")               # 别的工作区
    ev("i", 7, "03:1:1:1")                       # 不在所选册
    ev("j", 8, "02:1:1:8", kind="ctx_ruling")    # 不是 confirm
    assert ps.load_ai_nochar("w", {1, 2}, conn=con) == {"001": 1, "002": 2}
    assert ps.load_ai_nochar("w", None, conn=con) == {"001": 1, "002": 2, "003": 1}


def test_summarize_ai_nochar_not_in_pending_or_net():
    rows = [_row("001", "1:1:1"), _row("002", "2:1:1")]
    s = ps.summarize(rows, {"001": {}, "002": {}}, {}, {"001": {"jys": 1}}, {"001": 3, "003": 2})
    assert s["n"] == 2 and s["n_net"] == 3                    # 待审数、净降幅都不含 ai 级无字
    assert s["n_ai_nochar"] == 5
    assert s["vols"]["001"]["n_ai_nochar"] == 3 and s["vols"]["002"]["n_ai_nochar"] == 0
    md = ps.render(s, None, 5)
    assert "ai 级无字：5 格" in md and "| ai 级无字 |" in md


def test_ai_nochar_offline_and_prev():
    off = ps.summarize([_row("001", "1:1:1")], {"001": {}}, {})
    assert off["n_ai_nochar"] is None and off["vols"]["001"]["n_ai_nochar"] is None
    assert "ai 级无字：" not in ps.render(off, None, 5)       # 离线不出这一行
    prev = ps.summarize([_row("001", "1:1:1")], {"001": {}}, {}, {}, {"001": 1})
    now = ps.summarize([_row("001", "1:1:1")], {"001": {}}, {}, {}, {"001": 4})
    assert "ai 级无字：4（+3） 格" in ps.render(now, prev, 5)
