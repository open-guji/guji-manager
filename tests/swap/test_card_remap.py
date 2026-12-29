import json

import pytest

from guji_manager.review import pending_items as P
from guji_manager.swap import card_remap as CR

TID = "abcde12345"


@pytest.fixture
def write_on(monkeypatch):
    monkeypatch.setattr(P, "REMAP_WRITE", True)


pytestmark = pytest.mark.usefixtures("write_on")


def _char(tmp_path, cells):
    p = tmp_path / "001.char.json"
    p.write_text(json.dumps({"pages": [{"page": 1, "columns": [{"cells": [{"u": u, "a": a, "c": "字"} for u, a in cells.items()]}]}]}),
                 encoding="utf-8")
    return p


def _store(tmp_path, cards):
    st = P.ItemStore.open(tmp_path / "data", TID, "01")
    for i, (cell, u) in enumerate(cards):
        st.put(None, op="open", by="t", why="建", at="2026-12-29T00:00:00Z", id=f"pi_{i}", cell=cell, fp="", state="open", doc={}, src="x", u=u)
    st.save()
    return st


def _central(tmp_path):
    def query(sql, params):
        if "text_decision" in sql:
            return []
        st = P.ItemStore.open(tmp_path / "data", TID, "01")
        return [{"item_id": r["id"], "vol": "1", "u": r["u"], "cell": r["cell"]} for r in st.by_state("open")]
    return query


def _run(tmp_path, cells, sync=lambda ws: True, query=None, led=None, pages=None):
    return CR.after_swap(tmp_path, TID, "vol01", "01", _char(tmp_path, cells), data=tmp_path / "data", ws_id="w",
                         sync=sync, query=query or _central(tmp_path), led=cells if led is None else led, pages=pages)


def test_cards_follow_u_after_swap(tmp_path):
    _store(tmp_path, [("1:1:1", 5), ("1:1:3", 7)])
    r = _run(tmp_path, {5: "1:1:2", 7: "1:1:3"})
    assert r["done"] and r["moved"] == 1 and not r["stale"]
    assert sorted((x["cell"], x["u"]) for x in P.ItemStore.open(tmp_path / "data", TID, "01").by_state("open")) == [("1:1:2", 5), ("1:1:3", 7)]


def test_clashing_card_is_withdrawn_and_reported(tmp_path):
    _store(tmp_path, [("1:1:1", 5), ("1:1:2", 9)])      # 9 书文里已经没有：它的卡还占着新格
    r = _run(tmp_path, {5: "1:1:2"})
    assert not r["done"] and r["withdrawn"] == ["pi_0"]
    assert [x["id"] for x in P.ItemStore.open(tmp_path / "data", TID, "01").by_state("open")] == ["pi_1"]


def test_failed_sync_is_not_done(tmp_path):
    _store(tmp_path, [("1:1:1", 5)])
    r = _run(tmp_path, {5: "1:1:2"}, sync=lambda ws: False)
    assert not r["done"] and r["cmds"]


def test_stale_central_or_unreadable_is_not_done(tmp_path):
    _store(tmp_path, [])
    r = _run(tmp_path, {5: "1:1:2"}, query=lambda s, p: [] if "text_decision" in s else [{"item_id": "pi_z", "vol": "001", "u": 5, "cell": "1:1:1"}])
    assert not r["done"] and r["stale"] == [("pi_z", 5, "1:1:1", "1:1:2")]

    def boom(sql, params):
        raise RuntimeError("读不到")
    r = _run(tmp_path, {5: "1:1:2"}, query=boom)
    assert not r["done"] and "读不到" in r["summary"]


def test_card_only_votes_and_orphan_cards_are_not_done(tmp_path):
    _store(tmp_path, [("1:1:1", 5), ("1:1:3", 7)])      # 7 书文里没有了

    def query(sql, params):
        return [{"item": "pi_0"}] if "text_decision" in sql else _central(tmp_path)(sql, params)
    r = _run(tmp_path, {5: "1:1:2"}, query=query)
    assert not r["done"] and r["card_votes"] == ["pi_0"] and r["orphan"] == [("pi_1", 7, "1:1:3")]


def _open(tmp_path):
    return sorted((x["cell"], x["u"]) for x in P.ItemStore.open(tmp_path / "data", TID, "01").by_state("open"))


def test_unswapped_page_keeps_old_cell(tmp_path):
    """页单换包：没换的页账走在书文前头，卡跟账、不挪。"""
    _store(tmp_path, [("1:1:1", 5), ("2:1:1", 7)])
    r = _run(tmp_path, {5: "1:1:2", 7: "2:1:9"}, led={5: "1:1:2", 7: "2:1:1"}, pages={1: None})
    assert r["done"] and r["moved"] == 1 and r["lag_elsewhere"] == 1
    assert _open(tmp_path) == [("1:1:2", 5), ("2:1:1", 7)]


def test_ledger_behind_on_swapped_page_is_not_done(tmp_path):
    _store(tmp_path, [("1:1:1", 5)])
    r = _run(tmp_path, {5: "1:1:2"}, led={5: "1:1:1"})
    assert not r["done"] and r["moved"] == 0 and r["behind"] == [("pi_0", 5, "1:1:1", "1:1:2")]
    assert _open(tmp_path) == [("1:1:1", 5)]


def test_unsure_card_stops_all_writes(tmp_path):
    _store(tmp_path, [("1:1:1", 5), ("1:1:3", 7)])
    r = _run(tmp_path, {5: "1:1:2", 7: "1:1:5"}, led={5: "1:1:2", 7: "1:1:4"})
    assert not r["done"] and r["moved"] == 0 and [x[0] for x in r["unknown"]] == ["pi_1"]
    assert _open(tmp_path) == [("1:1:1", 5), ("1:1:3", 7)]


def test_no_ledger_stops_all_writes(tmp_path, monkeypatch):
    _store(tmp_path, [("1:1:1", 5)])
    monkeypatch.setattr(CR, "ledger_cells", lambda ch: None)
    r = CR.after_swap(tmp_path, TID, "vol01", "01", _char(tmp_path, {5: "1:1:2"}), data=tmp_path / "data", ws_id="w",
                      sync=lambda ws: True, query=_central(tmp_path))
    assert not r["done"] and "身份账" in r["summary"] and _open(tmp_path) == [("1:1:1", 5)]


def test_switch_off_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "REMAP_WRITE", False)
    _store(tmp_path, [("1:1:1", 5)])
    called = []
    r = _run(tmp_path, {5: "1:1:2"}, sync=lambda ws: called.append(ws) or True)
    assert not r["done"] and "只能干跑" in r["summary"] and "要挪 1" in r["summary"]
    assert not called and _open(tmp_path) == [("1:1:1", 5)]
