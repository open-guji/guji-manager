import json
import sqlite3

from guji_manager import pending_stats as P


def _conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE pending_items (ws, src_line, item_id, state, at, raw)")
    return c


def test_recheck_histories_orders_versions_and_reads_flag():
    c = _conn()
    rows = [("w", 1, "a", "open", "2026-11-01T00:00:00Z", {"doc": {"recheck": True}}),
            ("w", 2, "a", "open", "2026-12-01T00:00:00Z", {"doc": {"recheck": True, "ai": {}}}),
            ("w", 1, "b", "open", "2026-11-02T00:00:00Z", {"doc": {}}),
            ("x", 1, "a", "open", "2026-01-01T00:00:00Z", {"doc": {"recheck": True}})]
    for ws, ln, iid, st, at, raw in rows:
        c.execute("INSERT INTO pending_items VALUES (?,?,?,?,?,?)", (ws, ln, iid, st, at, json.dumps(raw)))
    h = P._recheck_histories(c, "w", ["a", "b", "a"])
    assert [r["at"] for r in h["a"]] == ["2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z"]
    assert h["a"][0]["doc"]["recheck"] is True and h["b"][0]["doc"]["recheck"] is False
    assert P._recheck_histories(c, "w", []) == {}


def test_since_uses_first_open_recheck_version():
    from guji_manager.review import settle_sync as S
    c = _conn()
    for ln, at in ((1, "2026-11-01T00:00:00Z"), (2, "2026-12-01T00:00:00Z")):
        c.execute("INSERT INTO pending_items VALUES (?,?,?,?,?,?)", ("w", ln, "a", "open", at, json.dumps({"doc": {"recheck": True}})))
    h = P._recheck_histories(c, "w", ["a"])
    assert S.recheck_since(h["a"]) == "2026-11-01T00:00:00Z"
