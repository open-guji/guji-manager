"""换包时挂在并入别号／作废号上的人裁挪到新号（12-23，三史换包前硬门槛）。"""
from guji_manager import waive as _waive
from guji_manager.swap import u_rehome as RH


def _rows():
    return [
        dict(old="5:1:1", new="5:1:1", oc="日", nc="日", kind="同格", note="按u"),
        dict(old="5:1:2", new="5:1:2", oc="月", nc="月", kind="同格", note="u7 并入 u70"),       # 并入别号
        dict(old="5:1:3", new="", oc="星", nc="", kind="删", u=8, note="u8 删掉"),               # 作废号，新包同格址发了新号
        dict(old="", new="5:1:3", oc="", nc="辰", kind="新增", note="u80"),
        dict(old="5:1:4", new="", oc="雲", nc="", kind="删", u=9, note="u9 删掉"),               # 作废号，新包同格址没有新号
        dict(old="5:1:5", new="", oc="雨", nc="", kind="删", u=10, note="u10 删掉"),
        dict(old="", new="5:1:5", oc="", nc="□", kind="新增", note="u100"),                      # 新格是占位
    ]


NEW = {"5:1:1": {"u": 1, "c": "日"}, "5:1:2": {"u": 70, "c": "月"}, "5:1:3": {"u": 80, "c": "辰"}, "5:1:5": {"u": 100, "c": "□"}}


def _pin(i, u, shape, level="human", key="03:5:1:1", web=False):
    return {"id": i, "u": u, "shape": shape, "level": level, "key": key, "web": web}


def test_plan_classes():
    pins = [_pin("a", 1, "日"),                       # 没挂空：u 在新包照常有
            _pin("b", 7, "月", key="03:5:1:2"),       # 并入别号、字同 → 挪
            _pin("c", 8, "星", key="03:5:1:3"),       # 作废号、新格字不同 → 不挪
            _pin("d", 9, "雲", key="03:5:1:4"),       # 新包同格址没有新号
            _pin("e", 10, "雨", key="03:5:1:5")]      # 新格占位 → 挪
    res = {x["id"]: x for x in RH.plan(_rows(), pins, NEW)}
    assert set(res) == {"b", "c", "d", "e"}
    assert res["b"]["结果"] == "挪" and res["b"]["nu"] == 70
    assert res["c"]["结果"] == "不挪·字不同" and "星" in res["c"]["原因"]
    assert res["d"]["结果"] == "没找到格"
    assert res["e"]["结果"] == "挪" and res["e"]["原因"] == "新格是占位／待审"
    # 新格在待审名单里也挪
    r2 = RH.plan(_rows(), [_pin("c", 8, "星", key="03:5:1:3")], NEW, pending={"5:1:3"})
    assert r2[0]["结果"] == "挪"


def test_already_done_and_gate(monkeypatch):
    pins = [_pin("b", 7, "月", key="03:5:1:2"), _pin("b~h", 70, "月", key="03:5:1:2")]
    res = RH.plan(_rows(), pins, NEW)
    assert [x["结果"] for x in res] == ["已挪"] and RH.unresolved(res) == []
    assert RH.gate(res) == (None, None)
    bad = RH.plan(_rows(), [_pin("d", 9, "雲", key="03:5:1:4"), _pin("x", 8, "星", level="ai", key="03:5:1:3")], NEW)
    assert len(RH.unresolved(bad)) == 1 and len(RH.unresolved(bad, None)) == 2       # AI 钉不拦
    stop, ok = RH.gate(bad)
    assert stop and "人裁挂空 1 条" in stop and ok is None
    _waive.grant(monkeypatch, "swap_rehome_waive", "书线看图确认")
    stop, ok = RH.gate(bad)
    assert stop is None and "书线看图确认" in ok


def test_tsv_columns():
    t = RH.tsv(RH.plan(_rows(), [_pin("b", 7, "月", key="03:5:1:2")], NEW))
    assert t.splitlines()[0].startswith("结果\t旧格") and "\t挪\t" in "\t" + t.splitlines()[1] + "\t"


def test_char_to_blank():
    """C1：同格／改号但旧真字被新包读成 □／空，swap_change_gate 不数、孤儿格也不看——char_to_blank 逐格列出；人裁保护格不算。"""
    from guji_manager.swap import booktext as B
    old = {"pages": [{"page": 5, "columns": [{"col": 1, "cells": [{"a": "5:1:1", "c": "日", "u": 1}, {"a": "5:1:2", "c": "月", "u": 2},
                                                                   {"a": "5:1:3", "c": "星", "u": 3}, {"a": "5:1:4", "c": "□", "u": 4}]}]}]}
    new = {"pages": [{"page": 5, "columns": [{"col": 1, "cells": [{"a": "5:1:1", "c": "□", "u": 1}, {"a": "5:1:2", "c": "月", "u": 2},
                                                                   {"a": "5:1:3", "c": "〓", "u": 3}, {"a": "5:1:4", "c": "□", "u": 4}]}]}]}
    rows = B.cell_table_by_u(old, new)
    assert B.char_to_blank(rows, old, new) == ["5:1:1「日」→5:1:1「□」", "5:1:3「星」→5:1:3「〓」"]
    assert B.char_to_blank(rows, old, new, {"5:1:1": "日"}) == ["5:1:3「星」→5:1:3「〓」"]


def test_char_to_blank_catches_banxin_columns_142():
    """兜底（总管 12-28）：后汉书 142 格版心列（排除原因 not_text，书文现字是真字），换包若照排除名单处理会全变 □——
    char_to_blank 不看排除原因，逐格列出，进孤儿格清单、要逐格 swap_delete_ok 才放；人裁／手改保护格不算。"""
    from guji_manager.swap import booktext as B
    n = 142
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": f"1:1:{i}", "c": "版"} for i in range(1, n + 1)]}]}]}
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": f"1:1:{i}", "c": "□"} for i in range(1, n + 1)]}]}]}
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}", "kind": "同"} for i in range(1, n + 1)]
    got = B.char_to_blank(rows, old, new)
    assert len(got) == n
    assert len(B.char_to_blank(rows, old, new, {"1:1:1": "版"})) == n - 1


def test_orphan_blank_item_marks_user_nonchar():
    """清单标注（总管 12-28，不自动豁免）：有字变空的格若是用户本人判无字，在条目里标出。"""
    from guji_manager.swap import booktext as B
    assert "用户本人判无字" in B.orphan_blank_label("1:1:1「版」→1:1:1「□」", {"1:1:1"})
    assert "用户本人判无字" not in B.orphan_blank_label("1:1:2「版」→1:1:2「□」", {"1:1:1"})
    assert "用户本人判无字" not in B.orphan_blank_label("1:1:2「版」→1:1:2「□」", None)


def test_sanguozhi_365_pipeline_excluded_cells_blocked_both_gates():
    """反例（总管 12-28，三国志版心列）：pipeline 来源的排除行（not_text）365 格书文是真字，换包若照排除名单处理会全变 □：
    excluded_check（读新包 evidence.excluded=pipeline:*）与 char_to_blank（有字变空）都必须逐格拦住，干跑「有字变 □」不得为 0 漏过。"""
    from guji_manager.swap import booktext as B, excluded_check as X
    cells = [f"{i // 20 + 1}:{i % 20 + 1}:1" for i in range(365)]
    rows = [{"old": a, "new": a, "kind": "同", "oc": "欽", "nc": "□"} for a in cells]
    excluded = {a: "pipeline:not_text" for a in cells}
    hit = X.excluded_lost(rows, excluded)
    assert sum(len(g["cells"]) for g in hit.values()) == 365
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": "欽"} for a in cells]}]}]}
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": "□"} for a in cells]}]}]}
    assert len(B.char_to_blank(rows, old, new)) == 365
