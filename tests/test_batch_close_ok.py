"""用户点名同意连单一起关的 AI 批（config/batch_close_ok.tsv）：只放这一批，逐格核。"""
from guji_manager.review import settle_sync as S

ROWS = {"B1": "2026-12-29T04:00:00Z"}


def _it(**k):
    return {"id": "a", "u": 1, "cell": "1:1:1", "state": "open", "at": "2026-12-28T00:00:00Z", "src": "script:blank-open", "doc": {}, **k}


def _ev(**k):
    return {"id": "e1", "u": 1, "key": "01:1:1:1", "ts": "2026-12-29T03:00:00Z", "v": "confirm", "lv": "ai", "batch": "B1", "shape": "甲", **k}


def _run(it=None, evs=None, text="甲", rows=ROWS, **k):
    it = it or _it()
    return S.batch_close_ids([it], evs or [_ev()], "01", {}, {"a": [it]}, rows, text_chars={1: text}, **k)


def test_named_batch_closes():
    assert _run()["a"]["id"] == "e1"


def test_other_batch_or_prefix_not():
    assert _run(evs=[_ev(batch="B1x")]) == {} and _run(evs=[_ev(batch="B")]) == {} and _run(rows={}) == {}


def test_text_must_match():
    assert _run(text="乙") == {} and _run(text="□") == {}
    assert S.batch_close_ids([_it()], [_ev()], "01", {}, {}, ROWS, text_chars=None) == {}


def test_any_non_ai_opinion_or_later_ruling_blocks():
    assert _run(evs=[_ev(), _ev(id="h", lv="human", shape="乙", ts="2026-12-01T00:00:00Z")]) == {}
    assert _run(evs=[_ev(), _ev(id="s", lv="reader", v="seg_defect", shape=None)]) == {}
    assert _run(evs=[_ev(), _ev(id="z", batch="B2", shape="乙", ts="2026-12-29T03:30:00Z")]) == {}


def test_card_opened_after_approval_stays():
    assert _run(it=_it(at="2026-12-29T05:00:00Z")) == {}


def test_stopped_held_or_marked_stay():
    assert _run(stopped={"a"}) == {} and _run(held_batches=frozenset({"B1"})) == {}
    assert _run(it=_it(doc={S.HOLD_FIELD: "unrec"})) == {}


def test_table_exact_rows(tmp_path):
    f = tmp_path / "t.tsv"
    f.write_text("# 注\nB1\tw1\t2026-12-29T04:00:00Z\t出处\t说明\nB2\tw1\t\t出处\t缺时刻\n", encoding="utf-8")
    assert S.batch_close_rows("w1", f) == {"B1": "2026-12-29T04:00:00Z"} and S.batch_close_rows("w2", f) == {}
    assert S.batch_close_rows("w1", tmp_path / "none") == {}
