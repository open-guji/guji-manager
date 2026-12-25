import pytest

from guji_manager.book_key import book_of_key, check_books, resolve_book


def test_book_of_key():
    assert book_of_key("03:12:3:4a") == "03" and book_of_key("v2:03:12:3:4") == "03"
    assert book_of_key("ctx:abc") is None and book_of_key(None) is None


def test_resolve_and_check():
    assert resolve_book("03:1:2:3", "03") == "03" and resolve_book("03:1:2:3", None) == "03"
    assert resolve_book("ctx:abc", "988x") == "988x"
    with pytest.raises(ValueError, match="册号"):
        resolve_book("03:1:2:3", "988mhdsvsz")
    with pytest.raises(ValueError, match="2 个"):
        check_books(["03:1:2:3", "03:1:2:4", "ctx:x"], "988mhdsvsz")


def test_pair_events_specs_reject_book_id():
    from guji_manager.review_pages import pair_audit
    decs = [{"id": "03:12:3:4", "status": "pick", "char": "甲", "cur": "乙"}, {"id": "03:12:3:5", "status": "ok", "cur": "丙"}]
    assert len(pair_audit.to_specs(decs, "03", "s")) == 2
    with pytest.raises(ValueError, match="03"):
        pair_audit.to_specs(decs, "988mhdsvsz", "s")
