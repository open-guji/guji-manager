"""点选「都不是／看不清」漏挂闸：接线（GM2 的 none_vote_check.check 打桩）。"""
from guji_manager.ops import none_vote_gate as G, none_vote_check as N

V = [{"ws": "w", "vol": "01", "cell": "1:1:1", "u": 5, "choice": "都不是", "rejected": "甲", "ts": ""}]


def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_NONE_VOTE_DIR", str(tmp_path / "nv"))
    monkeypatch.setenv("GUJI_BOOK_TEXT_ROOT", str(tmp_path))


def test_leak_gives_3_and_saves(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    monkeypatch.setattr(N, "check", lambda ws, vs, root, **k: [("w", "01", "1:1:1", 5, "都不是", "甲", "甲", "漏挂")])
    assert G.gate_votes([dict(v) for v in V]) == 3
    assert list((tmp_path / "nv").glob("*.tsv"))


def test_unreadable_is_failure_not_pass(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    monkeypatch.setattr(N, "check", lambda ws, vs, root, **k: [("w", "01", "1:1:1", 5, "都不是", "甲", "", "读不到书文／没有该 u")])
    assert G.gate_votes([dict(v) for v in V]) == 4


def test_no_book_text_or_ws_or_exception_fail(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_NONE_VOTE_DIR", str(tmp_path / "nv"))
    monkeypatch.delenv("GUJI_BOOK_TEXT_ROOT", raising=False); monkeypatch.delenv("GUJI_BOOK_TEXT", raising=False)
    assert G.gate_votes([dict(v) for v in V]) == 4
    _env(tmp_path, monkeypatch)
    assert G.gate_votes([{**V[0], "ws": ""}]) == 4
    def boom(*a, **k): raise RuntimeError("d1 down")
    monkeypatch.setattr(N, "check", boom)
    assert G.gate_votes([dict(v) for v in V]) == 4


def test_clean_is_0_and_empty_is_0(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    monkeypatch.setattr(N, "check", lambda ws, vs, root, **k: [("w", "01", "1:1:1", 5, "都不是", "甲", "乙", "书文已换字，没挂")])
    assert G.gate_votes([dict(v) for v in V]) == 0
    assert G.gate_votes([]) == 0


def test_gate_events_reads_skip_retract(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    seen = {}
    monkeypatch.setattr(N, "check", lambda ws, vs, root, **k: seen.setdefault("v", vs) and [])
    ev = [{"ws": "w", "ts": "t", "target": {"key": "01:1:1:1", "anchor": {"u": 7}}, "payload": {"v": "skip", "retract": True, "note": "都不是", "label_origin": "（参校 甲／机器 乙）"}}]
    assert G.gate_events(ev) == 0
    assert seen["v"][0]["u"] == 7 and seen["v"][0]["choice"] == "都不是"
