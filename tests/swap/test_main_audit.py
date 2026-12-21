import hashlib
import json

from guji_manager.swap import main_audit as M


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def test_compare_cord_flags_pages_whose_products_changed(tmp_path):
    for step in M.STEPS:
        (tmp_path / step).mkdir()
        (tmp_path / step / "p0001.json").write_bytes(b"A" + step.encode())
        (tmp_path / step / "p0002.json").write_bytes(b"NEW" + step.encode())
    page = lambda n, old: {"page": n, "cells": [{}, {}], "producers": {"cv": {"products_sha": {
        s: _sha((b"A" if not old else b"OLD") + s.encode()) for s in M.STEPS}}}}
    cord = {"pages": [page(1, False), page(2, True), {"page": 3, "cells": [{}], "producers": {}}]}
    r = M.compare_cord(cord, tmp_path)
    assert r["bad_pages"] == [2] and r["bad_cells"] == 2 and r["no_sha"] == [3] and r["pages"] == 3


def test_cord_path_matches_chapter_by_number(tmp_path):
    d = tmp_path / "Book" / "s" / "t" / "u" / "xxxxxxstu" / "default"
    d.mkdir(parents=True)
    (d / "30.cord.json").write_text("{}")
    assert M.cord_path(tmp_path, "xxxxxxstu", "030") == d / "30.cord.json"
    assert M.cord_path(tmp_path, "xxxxxxstu", "31") is None


def test_book_text_version_chapter_then_book(tmp_path):
    d = tmp_path / "Book" / "s" / "t" / "u" / "xxxxxxstu" / "default"
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps({"text_version": "0.1.0", "chapters": [{"file": "30.char.json", "text_version": "1.2.0"}]}))
    assert M.book_text_version(tmp_path, "xxxxxxstu", "30") == "1.2.0"
    assert M.book_text_version(tmp_path, "xxxxxxstu", "31") == "0.1.0"
