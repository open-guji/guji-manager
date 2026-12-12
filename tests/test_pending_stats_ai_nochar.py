"""pending-stats「ai 级无字」栏（AI 判无字 basis=ai_nochar，#1959）：单列计数，不进待审数、n_net。"""
import json
import sqlite3

import guji_manager.pending_stats as ps


def _row(vol, cell):
    return {"vol": vol, "cell": cell, "big": "Z", "sub": "Z1", "key": "k", "owner": "", "fix": "", "conc": "零散",
            "cause": "", "pending_reason": "unknown", "slim": False, "kind": "body", "wenyi": ""}


def test_load_ai_nochar_filters_and_dedups():
    con = sqlite3.connect(":memory:")
    con.execute("create table text_decision (id, ws, unit, kind, u, book, ts, level, confirmed, cell_key, value, extra)")

    def ev(i, u, key, v="nochar_ack", level="ai", basis="ai_nochar", ws="w", kind="confirm", unit="cell", ts="2026-12-06T00:00:00Z", shape=None):
        if kind != "confirm":                        # 不是 confirm 的事件不进 text_decision（回填只搬 kind=confirm）
            return
        p = {}
        if basis:
            p["basis"] = basis
        con.execute("insert into text_decision values (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, ws, unit, v, u, key.split(":")[0], ts, level, 1, key, shape or "", json.dumps(p)))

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
    # 同格后来人裁给了字：剔除（按 u 认，也按格号认）；人裁在 AI 之前的、后来人点无字的不剔
    ev("k1", 1, "01:2:3:9", v="confirm", level="human", basis=None, ts="2026-12-07T00:00:00Z", shape="王")   # 同册同 u、格号已变
    ev("k2", None, "02:1:1:2", v="confirm", level="human", basis=None, ts="2026-12-07T00:00:00Z", shape="玉")
    ev("k3", 2, "02:1:1:3", v="confirm", level="human", basis=None, ts="2026-12-05T00:00:00Z", shape="土")   # 早于 AI
    ev("k4", 1, "02:9:9:9", v="confirm", level="human", basis=None, ts="2026-12-07T00:00:00Z", shape="木")   # 别册同 u：不算
    assert ps.load_ai_nochar("w", {1, 2}, conn=con) == {"002": 1}
    ev("l1", 2, "02:1:1:3", v="confirm", level="human", basis=None, ts="2026-12-08T00:00:00Z", shape="土")
    ev("l2", 2, "02:1:1:3", v="nochar_ack", level="human", basis=None, ts="2026-12-09T00:00:00Z")          # 最新人裁又是无字：不剔
    assert ps.load_ai_nochar("w", {1, 2}, conn=con) == {"002": 1}
    assert ps.load_ai_nochar("w", None, conn=con) == {"002": 1, "003": 1}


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


def test_ai_nochar_key_fallback_only_without_u():
    """有 u 的格只按（册,u）配后来人裁：格号平移后同号的另一格（别的 u）人裁不能误剔（GM2 审 #1965）。"""
    con = sqlite3.connect(":memory:")
    con.execute("create table text_decision (id, ws, unit, kind, u, book, ts, level, confirmed, cell_key, value, extra)")

    def ev(i, u, key, v, level, ts, **pl):
        con.execute("insert into text_decision values (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i, "w", "cell", v, u, key.split(":")[0], ts, level, 1, key, pl.get("shape", ""), json.dumps({k: x for k, x in pl.items() if k != "shape"})))

    ev("a", 20, "05:1:1:1", "nochar_ack", "ai", "2026-12-06T00:00:00Z", basis="ai_nochar")
    ev("b", 21, "05:1:1:1", "confirm", "human", "2026-12-07T00:00:00Z", shape="王")      # 同格号、别的 u
    assert ps.load_ai_nochar("w", {5}, conn=con) == {"005": 1}
    ev("c", 20, "05:3:3:3", "confirm", "human", "2026-12-08T00:00:00Z", shape="王")      # 同 u（格号已变）：剔
    assert ps.load_ai_nochar("w", {5}, conn=con) == {}


def test_render_calibers_side_by_side():
    from guji_manager import pending_stats as PS
    txt = "\n".join(PS.render_calibers({"n_site_cells": 397, "n_open_all": 410}))
    assert "网站口径 | 397" in txt and "条目表 open | 410" in txt and "多出 13 格" in txt
    assert PS.render_calibers({}) == []                       # 离线没算：不出
