import json
from types import SimpleNamespace as R

from guji_manager.datastore import pending_cands_gate as G

REL = "ws/feedback/lists/pending/b/01.items.jsonl"


def row(line, **d):
    return R(src_path=REL, src_line=line, raw=json.dumps(d, ensure_ascii=False))


def test_new_open_without_cands_refused():
    rows = [row(1, id="a", state="open", cell="1:1:1", doc={"pending_reason": "recheck"})]
    bad = G.check_push("ws", rows, {(REL, 1)})
    assert [b["id"] for b in bad] == ["a"]


def test_with_cands_or_not_open_ok():
    rows = [row(1, id="a", state="open", doc={"cands": {"list": [{"c": "x"}]}}),
            row(2, id="b", state="withdrawn", doc={})]
    assert G.check_push("ws", rows, {(REL, 1), (REL, 2)}) == []


def test_old_item_new_version_not_judged():
    rows = [row(1, id="a", state="open", doc={}), row(2, id="a", state="open", doc={"note": "x"})]
    assert G.check_push("ws", rows, {(REL, 2)}) == []


def test_allowed_env(monkeypatch):
    monkeypatch.delenv(G.ALLOW_ENV)
    assert not G.allowed()
    monkeypatch.setenv(G.ALLOW_ENV, "1")
    assert G.allowed()


def test_stacked_cell_without_ring_exempt_with_ring_required():
    rows = [row(1, id="a", state="open", cell="58:6:19.2", doc={}),
            row(2, id="b", state="open", cell="58:6:20.1", doc={"stack": {"ring_char": "八"}})]
    assert [b["id"] for b in G.check_push("ws", rows, {(REL, 1), (REL, 2)})] == ["b"]


def test_ring_cards_and_merge():
    from guji_manager.review.cands_attach import ring_cards
    from guji_manager.review.cands_merge import merge_cands
    from guji_manager.review.pending_items import norm_cell
    items = [{"id": "x", "cell": "58:6:19.2", "u": None, "doc": {"stack": {"ring_char": "八"}}},
             {"id": "y", "cell": "58:6:19.1", "u": None, "doc": {}}]
    cards = ring_cards("bk", items)
    assert len(cards) == 1 and cards[0]["cands"]["list"][0]["c"] == "八"
    assert norm_cell(cards[0]["id"]) == norm_cell("58:6:19.2")


def test_empty_cands_refused_whatever_the_why():
    """CV3 12-22 更正：空表一律拒推（none／no_patch／not_triggered 都拦），提示按 why 说明怎么补。"""
    rows = [row(i, id=w, state="open", cell=f"1:1:{i}", doc={"cands": {"list": [], "why": w}})
            for i, w in enumerate(("none", "no_patch", "not_triggered"), 1)]
    bad = G.check_push("ws", rows, {(REL, 1), (REL, 2), (REL, 3)})
    assert sorted(b["id"] for b in bad) == ["no_patch", "none", "not_triggered"]
    m = G.message(bad)
    assert "guji model fetch" in m and "pending remap" in m and "guji pending cands" in m


def test_top_zero_warns_and_store_put_fixes(tmp_path):
    rows = [row(1, id="a", state="open", doc={"cands": {"list": [{"c": "x"}], "top": 0}}),
            row(2, id="b", state="open", doc={"cands": {"list": [{"c": "x"}], "top": 1}})]
    assert [b["id"] for b in G.top_zero("ws", rows, {(REL, 1), (REL, 2)})] == ["a"]
    from guji_manager.review import pending_items as P
    s = P.ItemStore(tmp_path / "x" / "001.items.jsonl")
    r = s.put(None, op="add", id="p1", cell="1:1:1", state="open", u=1,
              doc={"cands": {"v": "cands/1", "list": [{"c": "x"}, {"c": "y"}, {"c": "z"}, {"c": "w"}], "top": 0}})
    assert r["doc"]["cands"]["top"] == 3
