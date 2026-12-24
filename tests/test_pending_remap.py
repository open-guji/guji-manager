"""`guji pending remap`：重切后老条目按 u 挪到新格（GM2 12-06）。"""
from __future__ import annotations

from guji_manager.review import pending_items as P


def _store(tmp_path):
    s = P.ItemStore.open(tmp_path, "tbk0000000", "038")
    s.add("10:1:1", {"note": "甲"}, by="t", src="human:t", u=1)
    s.add("10:1:2", {"note": "乙"}, by="t", src="human:t", u=2)
    s.add("10:1:3", {"note": "丙"}, by="t", src="human:t", u=3)
    s.add("10:1:4", {}, by="t", src="human:t")                      # 无 u
    s.withdraw("10:1:2", by="t")
    return s


def test_plan_and_apply(tmp_path):
    s = _store(tmp_path)
    m = {1: "10:1:2", 2: "10:1:3", 3: "10:1:9"}                      # 链：u1→原 u2 的格，u2→原 u3 的格，u3 挪走
    plan = P.plan_remap(s, m.get)
    assert {(r["u"], n) for r, n in plan["move"]} == {(1, "10:1:2"), (2, "10:1:3"), (3, "10:1:9")}   # 链式互挪不算冲突
    assert len(plan["no_u"]) == 1
    assert len(P.plan_remap(s, {}.get)["retired"]) == 3
    res = P.apply_remap(s, plan, by="t")
    assert len(res) == 3
    live = {r["cell"]: (r.get("u"), r["state"], r["doc"].get("note")) for r in s.by_state("open", "withdrawn")}
    assert live["10:1:2"] == (1, "open", "甲")
    assert live["10:1:3"] == (2, "withdrawn", "乙")                   # 人撤下的仍撤下
    assert not [r for r in s.by_state("open") if r["cell"] == "10:1:1"]
    s.save()
    again = P.plan_remap(P.ItemStore.open(tmp_path, "tbk0000000", "038"), m.get)
    assert not again["move"] and not again["conflict"]               # 幂等


def test_conflict_not_touched(tmp_path):
    s = _store(tmp_path)
    plan = P.plan_remap(s, {1: "10:1:4", 2: "10:1:2", 3: "10:1:3"}.get)   # 10:1:4 被无 u 条目占着
    assert [(r["u"], n) for r, n, _ in plan["conflict"]] == [(1, "10:1:4")]
    assert not any(r["u"] == 1 for r, _ in plan["move"])


def test_remap_drops_cell_keyed_ref_fields(tmp_path):
    """挪格后整理本字按旧格取的会成邻格字（汉书 2:1:4，12-24）：refc／ref／refh 不带到新格，别的 doc 键照带。"""
    s = P.ItemStore.open(tmp_path, "tbk0000000", "038")
    s.add("10:1:1", {"note": "甲", "refc": "四", "ref": {"c": "四"}, "refh": "x"}, by="t", src="human:t", u=1)
    P.apply_remap(s, P.plan_remap(s, {1: "10:1:2"}.get), by="t")
    d = next(r for r in s.by_state("open") if r["cell"] == "10:1:2")["doc"]
    assert d["note"] == "甲" and not {"refc", "ref", "refh"} & set(d)
