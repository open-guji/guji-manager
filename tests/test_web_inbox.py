"""网站收件箱 web_inbox（A20 11-21）：--from-inbox（缺省）读票；--from-kv／GUJI_VOTES_FROM=kv 2026-11-29 退役。"""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from guji_manager import cli_cellvotes as C
from guji_manager.feedback import web_inbox as WI
from guji_manager.opinions import ingest as I

BOOK, REV = "sitebk0001", "004-r3"


@pytest.fixture(autouse=True)
def _no_ballots(monkeypatch):
    """网站精校票 12-13 起存 text_decision；这些旧测试只测 web_inbox 一侧，text_decision 一侧另有用例（test_web_ballots）"""
    monkeypatch.setattr(WI, "fetch_ballots", lambda book="", after=0, token_env=None, client=None: ([], int(after)))


def vote(a, choice, char="", voter="00000000-0000-7000-8000-000000000001", ts=1, rev=REV, **kw):
    return {"v": 1, "book": BOOK, "vol": "004", "a": a, "rev": rev, "choice": choice,
            **({"char": char} if char else {}), "note": "", "voter": voter, "ts": ts, **kw}


def rows_of(pairs, seq0=1):
    return [{"seq": seq0 + i, "kind": "cellreview", "key": k, "book": BOOK, "ts": v.get("ts", 0), "value": v}
            for i, (k, v) in enumerate(pairs)]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_fetch_pages_and_falls_back_on_401(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN", "bad")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "good")
    monkeypatch.delenv("GUJI_DATA_TOKEN_PROD", raising=False)
    seen = []
    pages = {0: {"items": rows_of([("cr:i:x:1:a", {}), ("cr:i:x:2:a", {})]), "next": 2, "hasMore": True},
             2: {"items": rows_of([("cr:i:x:3:a", {})], seq0=3), "next": None, "hasMore": False}}

    def opener(req, timeout=0):
        tok = req.headers["Authorization"].split()[1]
        after = int(req.full_url.split("after=")[1].split("&")[0])
        seen.append((tok, after))
        if tok == "bad":
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)
        return _Resp(json.dumps(pages[after]).encode())
    rows, seq = WI.fetch("cellreview", BOOK, opener=opener, base="https://x")
    assert len(rows) == 3 and seq == 3
    assert seen == [("bad", 0), ("good", 0), ("bad", 2), ("good", 2)]


def test_fetch_retries_5xx_and_timeouts(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN", "t")
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN_PROD", raising=False)
    n = {"c": 0}
    waits = []

    def opener(req, timeout=0):
        n["c"] += 1
        if n["c"] == 1:
            raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, None)
        if n["c"] == 2:
            raise TimeoutError("read timed out")
        return _Resp(json.dumps({"items": rows_of([("cr:i:x:1:a", {})]), "next": None, "hasMore": False}).encode())
    rows, seq = WI.fetch("cellreview", BOOK, opener=opener, base="https://x", sleep=waits.append)
    assert len(rows) == 1 and n["c"] == 3 and len(waits) == 2


def test_fetch_gives_up_after_retries_and_does_not_retry_4xx(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN", "t")
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN_PROD", raising=False)
    calls = []

    def mk(code):
        def opener(req, timeout=0):
            calls.append(code)
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
        return opener
    import pytest
    with pytest.raises(SystemExit):
        WI.fetch("cellreview", BOOK, opener=mk(500), base="https://x", sleep=lambda s: None)
    assert len(calls) == WI.RETRIES
    calls.clear()
    with pytest.raises(SystemExit):
        WI.fetch("cellreview", BOOK, opener=mk(404), base="https://x", sleep=lambda s: None)
    assert calls == [404]


def test_key_filters_and_probe_ignored():
    rows = rows_of([("cr:i:sitebk0001:pi_b:v1", {"n": 2}), ("cr:004-r3:sitebk0001:1:1:1:v1", {"n": 3}),
                    ("cr:i:sitebk0001:pi_a:v1", {"n": 1}), ("cr:004-r4:sitebk0001:1:1:1:v1", {"n": 4}),
                    ("cr:i:other:pi_a:v1", {"n": 9}), ("probe:tmp", {"n": 0})])
    assert [v["n"] for v in WI.item_votes(rows, BOOK)] == [1, 2]
    assert not hasattr(WI, "rev_votes") and not hasattr(WI, "rev_files")        # 按单版的旧票读法 2026-11-29 删了
    assert [v["n"] for v in WI.fix_values(rows_of([("cf:b", {"n": 2}), ("probe:x", {"n": 0}), ("cf:a", {"n": 1})]))] == [1, 2]


def _args(tmp_path, monkeypatch, out, **kw):
    import argparse
    ws = tmp_path / "ws"
    (ws / "feedback" / "events").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("GUJI_WORKSPACE", str(ws))
    monkeypatch.setenv("TOK", "t")
    base = dict(book="vol04", site_book=BOOK, rev=REV, cord=None, no_box_check=True, tol=8.0, include_none=True,
                from_file=None, from_kv=False, from_inbox=False, source="测试", out=str(out),
                pack=None, sheet=None, items=False, allow_empty=False)
    return argparse.Namespace(**{**base, **kw})


def test_draft_from_inbox(tmp_path, monkeypatch):
    """缺省读收件箱里按条目的票（cr:i:）；按单版的旧键票（cr:<rev>:）不读。"""
    from guji_manager.review import pending_items as P
    args0 = _args(tmp_path, monkeypatch, tmp_path / "ib", from_inbox=True)                # 先建 ws
    st = P.ItemStore.open(tmp_path / "ws", BOOK, "004")
    P.reconcile(st, [{"cell": "1:1:1", "why": ["R02"]}, {"cell": "1:1:2", "why": ["R02"]}], src="pipeline")
    st.save()
    ids = {r["cell"]: r["id"] for r in st.items.values()}
    iv = lambda cell, ch, voter="00000000-0000-7000-8000-000000000001", ts=1: vote(cell, "char", ch, voter=voter, ts=ts, item=ids[cell], ver=1)   # noqa: E731
    keyed = [(f"cr:i:{BOOK}:{ids['1:1:1']}:v1", iv("1:1:1", "甲", ts=5)),
             (f"cr:i:{BOOK}:{ids['1:1:2']}:v1", iv("1:1:2", "乙", ts=3)),
             (f"cr:{REV}:{BOOK}:1:1:3:v9", vote("1:1:3", "char", "旧", voter="v9"))]            # 旧键票：不读
    monkeypatch.setattr(WI, "fetch", lambda *a, **k: (rows_of(keyed), 9))
    C.cmd_draft(args0)
    rows = [json.loads(l) for l in (tmp_path / "ib" / "drafts.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 2 and "旧" not in json.dumps(rows, ensure_ascii=False)
    C.cmd_draft(_args(tmp_path, monkeypatch, tmp_path / "dflt"))                           # 什么来源都不给：缺省也读收件箱，结果相同
    for f in ("drafts.jsonl", "held.tsv"):
        a_, b_ = (tmp_path / "ib" / f), (tmp_path / "dflt" / f)
        assert a_.exists() == b_.exists()
        if a_.exists():
            assert a_.read_bytes() == b_.read_bytes(), f


def test_draft_from_kv_retired(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="已退役"):
        C.cmd_draft(_args(tmp_path, monkeypatch, tmp_path / "x", from_kv=True))
    monkeypatch.setenv("GUJI_VOTES_FROM", "kv")
    with pytest.raises(SystemExit, match="已退役"):
        C.cmd_draft(_args(tmp_path, monkeypatch, tmp_path / "y"))



def test_allow_empty_accepts_inbox(tmp_path, monkeypatch):
    monkeypatch.setattr(WI, "fetch", lambda *a, **k: ([], 0))
    args = _args(tmp_path, monkeypatch, tmp_path / "e", from_inbox=True, allow_empty=True)
    C.cmd_draft(args)
    meta = json.loads((tmp_path / "e" / "meta.json").read_text(encoding="utf-8"))
    assert meta["n_votes"] == 0 and meta["empty_confirmed"]["by_item"] == 0


def test_opinions_read_inbox_only_fixes():
    """改字意见照旧读；按单版的精校票不再从收件箱读（连这一类请求都不发）。"""
    fix = {"v": 1, "kind": "char", "book_id": BOOK, "volume": "4", "text_version": "0.1.0", "cell_id": "1:1:1",
           "old_char": "甲", "new_char": "乙", "voter": "abcdef12", "ts": 1}
    asked = []

    def fetch(kind, book, token_env=None):
        asked.append(kind)
        assert kind == "charfix", "不该再读 cellreview"
        return [{"seq": 1, "kind": "charfix", "key": "cf:x", "book": BOOK, "ts": 1, "value": fix}], 1
    ib = I.read_inbox(BOOK, fetch=fetch)
    snap = I.Sources(fixes=[fix])
    ids = lambda s: [(i.op.id, i.source) if i.op else i.drop for i in I.incoming(s, BOOK)]  # noqa: E731
    assert ids(ib) == ids(snap) and ib.cellreview == {} and asked == ["charfix"]


def test_tombstones_skipped():
    rows = rows_of([(f"cr:i:{BOOK}:pi_a:v1", {"item": "pi_a", "voter": "v1", "choice": "char"}),
                    (f"cr:i:{BOOK}:pi_b:v1", {"deleted": True}),
                    (f"cr:{REV}:{BOOK}:1:1:1:v1", {"deleted": True}),
                    (f"cr:004-r4:{BOOK}:1:1:1:v1", {"deleted": True})])
    assert [v["item"] for v in WI.item_votes(rows, BOOK)] == ["pi_a"]


def test_by_prefix_reads_without_book(monkeypatch):
    got = {}

    def fake_fetch(kind, book="", **kw):
        got["args"] = (kind, book)
        return [{"seq": 1, "kind": kind, "key": "th:x:2", "book": "", "ts": 0, "value": {"n": 2}},
                {"seq": 2, "kind": kind, "key": "th:x:1", "book": "", "ts": 0, "value": {"n": 1}},
                {"seq": 3, "kind": kind, "key": "th:x:3", "book": "", "ts": 0, "value": {"deleted": True}},
                {"seq": 4, "kind": kind, "key": "th:y:1", "book": "", "ts": 0, "value": {"n": 9}}], 4
    monkeypatch.setattr(WI, "fetch", fake_fetch)
    assert [v["n"] for v in WI.by_prefix("thread", "th:x:")] == [1, 2]
    assert got["args"] == ("thread", "")


def test_votes_default_is_inbox(monkeypatch):
    import argparse
    from guji_manager import cli_cellvotes as CV, collect as C
    monkeypatch.delenv("GUJI_VOTES_FROM", raising=False)
    assert C.votes_from_flag() == "--from-inbox"
    a = argparse.Namespace(from_kv=False, from_inbox=False, from_file=None)
    assert CV._live(a) and a.from_inbox
    b = argparse.Namespace(from_kv=False, from_inbox=False, from_file="x.jsonl")
    assert not CV._live(b)
    monkeypatch.setenv("GUJI_VOTES_FROM", "kv")                       # 退役：不再悄悄改读别的来源
    with pytest.raises(SystemExit, match="kv 已退役"):
        C.votes_from_flag()
    with pytest.raises(SystemExit, match="已退役"):
        CV._live(argparse.Namespace(from_kv=False, from_inbox=False, from_file=None))
