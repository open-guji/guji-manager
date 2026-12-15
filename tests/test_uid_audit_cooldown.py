from datetime import datetime, timedelta, timezone

from guji_manager.uid import audit


class _S:
    def __init__(self, rows):
        self.rows = rows

    def list_jobs(self, conn, **kw):
        return self.rows


def _row(h, hours_ago):
    t = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"spec_hash": h, "finished_at": t}


def test_recent_failures_counts_only_same_hash_in_window():
    s = _S([_row("a", 1), _row("a", 2), _row("a", 20), _row("b", 1)])
    assert audit._recent_failures(s, None, "bid", "11", "a") == 2
    assert audit._recent_failures(s, None, "bid", "11", "b") == 1


def test_recent_failures_query_error_does_not_block():
    class Bad:
        def list_jobs(self, *a, **k):
            raise RuntimeError("x")
    assert audit._recent_failures(Bad(), None, "bid", "11", "a") == 0
