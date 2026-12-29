"""`guji pending remap`：重切后老条目按 u 挪到新格（GM2 12-06）。"""
from __future__ import annotations

import pytest

from guji_manager.review import pending_items as P


@pytest.fixture
def write_on(monkeypatch):
    monkeypatch.setattr(P, "REMAP_WRITE", True)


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
    plan = P.plan_remap(s, m.get, m.get)
    assert {(r["u"], n) for r, n in plan["move"]} == {(1, "10:1:2"), (2, "10:1:3"), (3, "10:1:9")}   # 链式互挪不算冲突
    assert len(plan["no_u"]) == 1
    assert len(P.plan_remap(s, {}.get, {}.get)["retired"]) == 3
    res = P.apply_remap(s, plan, by="t")
    assert len(res) == 3
    live = {r["cell"]: (r.get("u"), r["state"], r["doc"].get("note")) for r in s.by_state("open", "withdrawn")}
    assert live["10:1:2"] == (1, "open", "甲")
    assert live["10:1:3"] == (2, "withdrawn", "乙")                   # 人撤下的仍撤下
    assert not [r for r in s.by_state("open") if r["cell"] == "10:1:1"]
    s.save()
    again = P.plan_remap(P.ItemStore.open(tmp_path, "tbk0000000", "038"), m.get, m.get)
    assert not again["move"] and not again["conflict"]               # 幂等


def test_conflict_not_touched(tmp_path):
    s = _store(tmp_path)
    m = {1: "10:1:4", 2: "10:1:2", 3: "10:1:3"}                        # 10:1:4 被无 u 条目占着
    plan = P.plan_remap(s, m.get, m.get)
    assert [(r["u"], n) for r, n, _ in plan["conflict"]] == [(1, "10:1:4")]
    assert not any(r["u"] == 1 for r, _ in plan["move"])


def test_remap_drops_cell_keyed_ref_fields(tmp_path):
    """挪格后整理本字按旧格取的会成邻格字（汉书 2:1:4，12-24）：refc／ref／refh 不带到新格，别的 doc 键照带。"""
    s = P.ItemStore.open(tmp_path, "tbk0000000", "038")
    s.add("10:1:1", {"note": "甲", "refc": "四", "ref": {"c": "四"}, "refh": "x"}, by="t", src="human:t", u=1)
    P.apply_remap(s, P.plan_remap(s, {1: "10:1:2"}.get, {1: "10:1:2"}.get), by="t")
    d = next(r for r in s.by_state("open") if r["cell"] == "10:1:2")["doc"]
    assert d["note"] == "甲" and not {"refc", "ref", "refh"} & set(d)


def test_direction():
    """账和书文一致才挪；账走在书文前头（书文落后）和账落后于书文都不挪；三处对不拢＝判不出。"""
    d = P.remap_direction
    assert d("1:1:1", "1:1:2", "1:1:2") == "move"
    assert d("1:1:2", "1:1:2", "1:1:2") == "same"
    assert d("1:1:1", "1:1:2", "1:1:1") == "same"      # 账进了新切分、书文没换：卡跟书文是对的
    assert d("1:1:2", "1:1:2", "1:1:1") == "lag"
    assert d("1:1:2", "1:1:2", None) == "lag"
    assert d("1:1:1", None, "1:1:1") == "same"
    assert d("1:1:1", None, None) == "gone"
    assert d("1:1:3", "1:1:2", "1:1:1") == "unknown"
    assert d("1:1:1", "1:1:2", None) == "unknown"
    assert d("1:1:1", None, "1:1:2") == "unknown"


def _cli(tmp_path, monkeypatch, led, book, apply=True):
    import argparse
    from types import SimpleNamespace
    from guji_manager import cell_ref
    from guji_manager import cli_pending as C
    st = P.ItemStore.open(tmp_path, "tbk0000000", "038")
    for i, (cell, u) in enumerate([("1:1:1", 5), ("1:1:3", 7)]):
        st.put(None, op="open", by="t", why="建", at="2026-12-29T00:00:00Z", id=f"pi_{i}", cell=cell, fp="", state="open", doc={}, src="x", u=u)
    st.save()
    monkeypatch.setattr(cell_ref, "_ledger", lambda b: SimpleNamespace(exists=True, current=lambda: {f"38:{c}": u for u, c in led.items()}))
    monkeypatch.setattr(C, "_book_cells", lambda a, tid, ch: book)
    a = argparse.Namespace(book_text="x", apply=apply, book="vol38", why="", sync=False, workspace=None)
    monkeypatch.setattr(C, "_publish", lambda *x, **k: None)
    rc = C._remap(a, st, None, "038", tmp_path, "t")
    return rc, sorted((r["cell"], r["u"]) for r in P.ItemStore.open(tmp_path, "tbk0000000", "038").by_state("open"))


def test_remap_cli_leaves_book_lag_alone(tmp_path, monkeypatch, capsys, write_on):
    rc, got = _cli(tmp_path, monkeypatch, led={5: "1:1:1", 7: "1:1:3"}, book={5: "1:1:2"})
    assert rc == 0 and got == [("1:1:1", 5), ("1:1:3", 7)] and "书文落后等换包 2" in capsys.readouterr().out


def test_remap_cli_writes_nothing_when_unsure(tmp_path, monkeypatch, capsys, write_on):
    rc, got = _cli(tmp_path, monkeypatch, led={5: "1:1:2", 7: "1:1:4"}, book={5: "1:1:2", 7: "1:1:5"})
    assert rc == 2 and got == [("1:1:1", 5), ("1:1:3", 7)] and "一张都没写" in capsys.readouterr().out


def test_remap_book_cells_stops_without_origin_dev(tmp_path, monkeypatch):
    import argparse
    import pytest
    from guji_manager import cli_pending as C
    monkeypatch.delenv("GUJI_BOOK_TEXT", raising=False)
    for repo in (None, str(tmp_path)):
        with pytest.raises(SystemExit):
            C._book_cells(argparse.Namespace(book_text=repo), "tbk0000000", "038")


def test_remap_cli_refuses_apply_while_switch_off(tmp_path, monkeypatch, capsys):
    assert P.REMAP_WRITE is False
    rc, got = _cli(tmp_path, monkeypatch, led={5: "1:1:2"}, book={5: "1:1:2"})
    assert rc == 2 and got == [("1:1:1", 5), ("1:1:3", 7)] and "只能干跑" in capsys.readouterr().out
