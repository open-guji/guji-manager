from guji_manager import ruling_anchor as RA
from guji_manager.decisions_sync import _row_has_page_sha


def _ev(cell, anchor=None):
    return {"target": {"key": cell, "anchor": {} if anchor is None else anchor}, "payload": {"cell": cell}}


def test_stamp_page_sha_fills_and_counts(monkeypatch):
    monkeypatch.setattr(RA, "page_sha", lambda root, book, page: f"sha{book}{page}" if page != 9 else (_ for _ in ()).throw(FileNotFoundError("x")))
    evs = [_ev("hh:1:2:3"), _ev("hh:9:2:3"), _ev("hh:1:2:4", {"page_sha": "keep"})]
    got, miss = RA.stamp_page_sha(evs, "/tmp/p")
    assert (got, miss) == (1, 1)
    assert evs[0]["target"]["anchor"]["page_sha"] == "shahh1" and evs[2]["target"]["anchor"]["page_sha"] == "keep"
    assert "page_sha" not in evs[1]["target"]["anchor"]


def test_stamp_page_sha_without_products_is_noop():
    evs = [_ev("hh:1:2:3")]
    assert RA.stamp_page_sha(evs, None) == (0, 1) and "page_sha" not in evs[0]["target"]["anchor"]


def test_row_has_page_sha():
    assert _row_has_page_sha({"target": {"anchor": {"page_sha": "x"}}})
    assert not _row_has_page_sha({"target": {"anchor": {"u": 5}}})
