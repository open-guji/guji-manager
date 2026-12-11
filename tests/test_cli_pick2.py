import guji_manager.cli_pick2 as p
from guji_manager import cli_refvotes


def test_build_cards_sorted_no_score():
    rows = [{"key": "068:1:3:8", "u": "5", "参校字": "㢮", "机器字": "陁", "cat": "sim", "pair": "a"},
            {"key": "068:2:3:8", "u": "6", "参校字": "X", "机器字": "Y", "cat": "dis", "pair": "b"}]
    cards, nobox = p.build_cards(rows, "qtw", {"068:1:3:8": {"box": [1, 2, 3, 4], "canvasWidth": 9}})
    assert [c["cat"] for c in cards] == ["dis", "sim"] and nobox == 1
    assert all("score" not in c for c in cards)


def test_votes_to_events(monkeypatch):
    monkeypatch.setattr(p, "_src_rev", lambda *a: None)
    base = {"vol": "068", "a": "1:3:8", "u": 5, "ref_c": "㢮", "ch_c": "陁", "order": "ref-left"}
    votes = [{**base, "choice": "ref", "at": "2026-12-11T01:00:00"},
             {**base, "choice": "char", "at": "2026-12-11T02:00:00"},
             {**base, "vol": "068", "a": "2:3:8", "u": 6, "choice": "split", "at": "2026-12-11T03:00:00"},
             {**base, "a": "3:3:8", "u": 7, "choice": "other", "char": "Z", "at": "2026-12-11T04:00:00"}]
    ev = p.build_events(votes, "H-web-1211-pick2", "web")
    assert len(ev) == 3
    assert ev[0]["payload"]["shape"] == "陁" and ev[0]["payload"]["pick2"] is True
    assert ev[1]["payload"]["v"] == "skip" and ev[1]["payload"]["retract"]
    assert ev[2]["payload"]["shape"] == "Z" and ev[2]["payload"]["channel"] == "web_vote"


def test_inbox_votes_filters_pick2():
    rows = [{"seq": 1, "key": "k1", "value": {"kind": "pick2", "book": "b", "vol": "68", "a": "1:3:8", "u": 5,
                                              "choice": "ref", "ref_c": "x", "ch_c": "y", "ts": "2026-12-11T01:00:00Z"}},
            {"seq": 2, "key": "k2", "value": {"kind": "other", "book": "b"}}]
    v = p.inbox_votes("b", fetch=lambda kind, book: (rows if kind == "pick2" else [], 2))
    assert len(v) == 1 and v[0]["vol"] == "068" and v[0]["choice"] == "ref"
