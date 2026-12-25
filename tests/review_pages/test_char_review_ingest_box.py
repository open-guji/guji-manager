"""char_review ingest：人裁 confirm 带出页那一版的格框（KX 第 3 册 12-09：只带格号的 479 条重切后全判 unanchored）。"""
from guji_manager import _cv
from guji_manager.review_pages import char_review
from guji_manager.uid import source


def test_review_boxes(monkeypatch):
    monkeypatch.setattr(_cv, "ProductStore", lambda: object(), raising=False)
    monkeypatch.setattr(_cv, "_cells_versions", lambda b, p, s: [("current", 0.0, None, f"cells{p}")], raising=False)
    idx = {(4, 23, "b"): ([1.0, 2.0, 3.0, 4.0], "jiazhu"), (2, 5, ""): ([5.0, 6.0, 7.0, 8.0], "big")}
    monkeypatch.setattr(_cv, "_cell_index", lambda cells: idx if cells == "cells29" else {}, raising=False)
    monkeypatch.setattr(source, "page_cells_sha", lambda b, p, s: "sha")
    boxes, miss = char_review._review_boxes("03", ["03:29:4:23b", "03:29:2:5", "03:30:1:1"])
    assert miss == ["03:30:1:1"]
    assert boxes["03:29:4:23b"] == {"space": "raw_page_px@top-right", "bbox": [1.0, 2.0, 3.0, 4.0],
                                   "source": "char_review", "cells_sha": "sha"}
    assert boxes["03:29:2:5"]["bbox"] == [5.0, 6.0, 7.0, 8.0]


def test_ingest_ai_bad_emits_not_a_char(monkeypatch, tmp_path):
    """AI 级 ingest：「不对」的格出 confirm＋v=not_a_char（level=ai、channel=llm、actor=model），不是静默剔除（CV2 12-21）。"""
    import json
    import types
    got = []

    class FakeLog:
        def latest_seq(self, b):
            return 0

        def _rev_gate(self):
            return types.SimpleNamespace(rev=lambda b: None)

        def append(self, evs):
            got.extend(evs)
            return len(evs)
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(_cv, "EventLog", FakeLog, raising=False)
    monkeypatch.setattr(char_review, "_review_boxes", lambda b, ids: ({}, []))
    import guji_manager.feedback.consumers as C
    monkeypatch.setattr(C, "route_and_consume", lambda *a, **k: None, raising=False)
    r = tmp_path / "r.json"
    r.write_text(json.dumps({"book": "03", "ok": [["03:1:2:3", "甲"], ["03:1:2:4", "乙"]], "bad": ["03:1:2:4"]}))
    a = types.SimpleNamespace(result=str(r), batch="b1", reviewer="claude-KX", level="ai", dry_run=False, allow_no_box=True)
    try:
        char_review.cmd_ingest(a)
    except SystemExit:
        pass
    assert len(got) == 2
    ok, bad = got
    assert ok.actor == "model" and ok.payload["level"] == "ai"         # AI 级的 confirm 也写 actor=model（12-22）
    assert ok.payload["v"] == "confirm" and bad.payload["v"] == "not_a_char" and bad.payload["shape"] == "乙"
    assert bad.actor == "model" and bad.payload["level"] == "ai" and bad.payload["channel"] == "llm"


def test_ingest_human_keeps_actor_user(monkeypatch, tmp_path):
    import json
    import types
    got = []

    class FakeLog:
        def latest_seq(self, b):
            return 0

        def _rev_gate(self):
            return types.SimpleNamespace(rev=lambda b: None)

        def append(self, evs):
            got.extend(evs)
            return len(evs)
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(_cv, "EventLog", FakeLog, raising=False)
    monkeypatch.setattr(char_review, "_review_boxes", lambda b, ids: ({}, []))
    import guji_manager.feedback.consumers as C
    monkeypatch.setattr(C, "route_and_consume", lambda *a, **k: None, raising=False)
    r = tmp_path / "r.json"
    r.write_text(json.dumps({"book": "03", "ok": [["03:1:2:3", "甲"]], "bad": []}))
    a = types.SimpleNamespace(result=str(r), batch="b2", reviewer="sheldon", level="human", dry_run=False, allow_no_box=True)
    char_review.cmd_ingest(a)
    assert len(got) == 1 and got[0].actor == "user" and got[0].payload["level"] == "human"
