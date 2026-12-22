"""pending-stats 文意字组两栏（混用字组 v3 第 5.6／10.3 节，12-04）：文意待审单列、文意多数票按事件计数。"""
import json
import sqlite3

import guji_manager.pending_stats as ps

W = {"jys": frozenset("己已巳"), "ry": frozenset("日曰"), "wushu": frozenset("戍戌")}


def test_wenyi_of_by_chars_and_grp():
    assert ps.wenyi_of({"ref": "已", "lib_top": [{"c": "巳"}]}, W) == "jys"
    assert ps.wenyi_of({"ref": {"c": "曰"}}, W) == "ry"                      # 只有一个字可看且在组里
    assert ps.wenyi_of({"ref": "日", "lib_top": [{"c": "口"}]}, W) == ""      # 日 vs 口 不算日曰
    assert ps.wenyi_of({"ref": "戊", "lib_top": [{"c": "戌"}]}, W) == ""      # 戊 不在文渊阁戍戌组
    assert ps.wenyi_of({"grp": {"id": "ry", "m": ["日", "曰"]}}, W) == "ry"
    assert ps.wenyi_of({"ref": "已"}, {}) == ""


def _row(vol, cell, wenyi="", kind="body"):
    return {"vol": vol, "cell": cell, "big": "Z", "sub": "Z1", "key": "k", "owner": "", "fix": "", "conc": "零散",
            "cause": "", "pending_reason": "unknown", "slim": False, "kind": kind, "wenyi": wenyi}


def test_summarize_counts_wenyi_and_majority():
    rows = [_row("001", "1:1:1", "jys"), _row("001", "1:1:2"), _row("002", "2:1:1", "ry"), _row("002", "39:1:1", "ry", "roster")]
    s = ps.summarize(rows, {"001": {}, "002": {}}, {}, {"001": {"jys": 3}, "003": {"jys": 1}})
    assert s["n"] == 3 and s["n_wenyi"] == 2 and s["by_wenyi"] == {"jys": 1, "ry": 1}   # 非正文页的不计
    assert s["n_majority"] == 4 and s["by_majority"] == {"jys": 4}
    assert s["vols"]["001"]["n_wenyi"] == 1 and s["vols"]["001"]["n_majority"] == 3
    md = ps.render(s, None, 5)
    assert "文意待审 | 2" in md and "文意多数票（低置信） | 4" in md


def test_summarize_offline_majority_none():
    s = ps.summarize([_row("001", "1:1:1")], {"001": {}}, {})
    assert s["n_majority"] is None and s["vols"]["001"]["n_majority"] is None
    assert "文意字组" not in ps.render(s, None, 5)                       # 两栏都空不出这一节


def test_analyse_marks_wenyi(monkeypatch):
    monkeypatch.setattr(ps, "_group_of", lambda ch: None)
    lists = {"001": {"cells": [{"cell": "1:1:1", "ref": "已", "lib_top": [{"c": "己"}]}, {"cell": "1:1:2", "ref": "官"}]}}
    rows = ps.analyse(lists, {}, wgroups=W)
    assert [r["wenyi"] for r in rows] == ["jys", ""]
    assert [r["wenyi"] for r in ps.analyse(lists, {})] == ["", ""]      # 不给组＝与改前一样


def test_load_majority_dedup_by_u():
    con = sqlite3.connect(":memory:")
    con.execute("create table text_decision (id, ws, unit, kind, u, cell_key, extra, level)")
    ev = lambda i, u, key, rel="majority", g="jys", ws="w", lv="ai": con.execute(
        "insert into text_decision values (?,?,?,?,?,?,?,?)", (i, ws, "cell", "ok", u, key, json.dumps({"release": rel, "group": g}), lv))
    ev("a", 1, "01:2:3:4")
    ev("b", 1, "01:2:3:4")                 # 同 u 重复
    ev("c", 2, "02:1:1:1", g="ry")
    ev("d", None, "02:1:1:2")              # 无 u 按格号
    ev("e", 3, "02:1:1:3", rel="high")     # 不是多数票
    ev("f", 4, "02:1:1:4", ws="x")         # 别的工作区
    ev("g", 5, "03:1:1:1")
    ev("h", 6, "01:9:9:9", lv="human")     # 多数票只在 AI 级（12-22 起按 level=ai 走索引；汉书 994／全唐文 198 行全是 ai）
    out = ps.load_majority("w", {1, 2}, conn=con)
    assert out == {"001": {"jys": 1}, "002": {"ry": 1, "jys": 1}}


def test_render_net_change_excludes_majority():
    prev = ps.summarize([_row("001", "1:1:1"), _row("001", "1:1:2"), _row("001", "1:1:3")], {"001": {}}, {}, {})
    now = ps.summarize([_row("001", "1:1:1")], {"001": {}}, {}, {"001": {"jys": 1}})
    assert prev["n_net"] == 3 and now["n_net"] == 2
    md = ps.render(now, prev, 5)
    assert "待审数变化 -2，其中多数票新落定 +1" in md and "待审净变化 -1" in md
    old = {k: v for k, v in prev.items() if k not in ("n_majority", "n_net")}      # 旧版 summary 没有多数票栏
    assert "不同口径" in ps.render(now, old, 5)
