"""bench 单逐条结果写回任务结果：超 200 KB 也存全量（12-02 史記 decide 2951 行只回 1527 行）。"""
from __future__ import annotations

import json

from guji_manager.jobs import items


def _txt(n):
    return "".join(json.dumps({"id": f"book:vol01:{i}:1:1", "ok": True, "outcome": "放对", "algo": "子", "truth": "子"},
                              ensure_ascii=False) + "\n" for i in range(n))


def test_small_kept_as_head_only():
    t = _txt(10)
    d = items.pack(t)
    assert d["items_head"] == t and "items_gz" not in d and not d["items_truncated"] and d["items_total"] == 10
    assert items.unpack(d) == (t, True)


def test_large_stored_full_gz():
    t = _txt(5000)
    assert len(t) > items.HEAD
    d = items.pack(t)
    assert len(d["items_head"]) == items.HEAD and d["items_gz"] and not d["items_truncated"] and d["items_total"] == 5000
    assert items.unpack(json.loads(json.dumps(d))) == (t, True)


def test_too_large_marked_truncated(monkeypatch):
    monkeypatch.setattr(items, "GZ_MAX", 10)
    d = items.pack(_txt(5000))
    assert d["items_truncated"] and "items_gz" not in d
    txt, full = items.unpack(d)
    assert not full and len(txt) == items.HEAD


def test_old_rows_without_gz_are_partial():
    t = _txt(5000)
    old = {"items_head": t[:200_000], "items_total": 5000, "items_truncated": True}
    assert items.unpack(old)[1] is False
