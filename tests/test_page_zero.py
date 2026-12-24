from guji_manager import page_zero as Z


def _ch(pages):
    return {"pages": [{"page": p, "columns": [{"cells": [{"a": f"{p}:1:{i + 1}", "c": c} for i, c in enumerate(cs)]}]} for p, cs in pages.items()]}


def test_zeroed_page_blocked():
    old, new = _ch({1: "天地", 2: "玄黃"}), _ch({1: "天地", 2: "□□"})
    assert list(Z.zeroed_pages(old, new)) == [2]
    assert list(Z.zeroed_pages(old, _ch({1: "天地"}))) == [2]


def test_skip_pages_pass_and_one_char_is_enough():
    old = _ch({1: "天地", 2: "玄黃"})
    assert Z.zeroed_pages(old, _ch({1: "天地"}), {2}) == {}
    assert Z.zeroed_pages(old, _ch({1: "天地", 2: "玄□"})) == {}


def test_pack_missing():
    assert list(Z.pack_missing_pages(_ch({1: "天", 2: "地"}), _ch({1: "天"}))) == [2]
    assert Z.pack_missing_pages(_ch({1: "天", 2: "地"}), _ch({1: "天"}), {2}) == {}
