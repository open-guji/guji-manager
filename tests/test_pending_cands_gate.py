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


def test_empty_cands_why_none_refused_no_patch_ok():
    """CV3 12-22：no_patch／not_triggered 是正常的空表；none（算过没候选）多半环境有问题，拒推并提示先查。"""
    rows = [row(1, id="a", state="open", cell="1:1:1", doc={"cands": {"list": [], "why": "none"}}),
            row(2, id="b", state="open", cell="1:1:2", doc={"cands": {"list": [], "why": "no_patch"}}),
            row(3, id="c", state="open", cell="1:1:3", doc={"cands": {"list": [], "why": "not_triggered"}})]
    bad = G.check_push("ws", rows, {(REL, 1), (REL, 2), (REL, 3)})
    assert [b["id"] for b in bad] == ["a"]
    assert "guji model fetch" in G.message(bad)
