from guji_manager import verify_fill as V


def _ch(cells):
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [dict(x) for x in cells]}]}]}


def test_never_mode_keeps_blank():
    old = _ch([{"a": "1:1:1", "c": "□", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2}])
    new = _ch([{"a": "1:1:1", "c": "繼", "u": 1}, {"a": "1:1:2", "c": "麗", "u": 2}])
    d = []
    held = V.apply_verify_fill(new, old, {1: ("先核再填", "x")}, {"1:1:1": "繼"}, None, d)
    cs = {x["a"]: x["c"] for x in new["pages"][0]["columns"][0]["cells"]}
    assert cs == {"1:1:1": "□", "1:1:2": "麗"} and held == [("1:1:1", "□", "繼", "□")] and d[0]["规则"] == "先核再填"


def test_ref_match_mode():
    old = _ch([{"a": "1:1:1", "c": "□", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2}])
    new = _ch([{"a": "1:1:1", "c": "繼", "u": 1}, {"a": "1:1:2", "c": "麗", "u": 2}])
    V.apply_verify_fill(new, old, {1: ("对位同才填", "x"), 2: ("对位同才填", "x")}, {"1:1:1": "繼", "1:1:2": "魔"})
    cs = {x["a"]: x["c"] for x in new["pages"][0]["columns"][0]["cells"]}
    assert cs == {"1:1:1": "繼", "1:1:2": "□"}


def test_real_char_and_protected_untouched():
    old = _ch([{"a": "1:1:1", "c": "甲", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2}])
    new = _ch([{"a": "1:1:1", "c": "乙", "u": 1}, {"a": "1:1:2", "c": "丙", "u": 2}])
    V.apply_verify_fill(new, old, {1: ("先核再填", "x"), 2: ("先核再填", "x")}, {}, {"1:1:2": "丙"})
    cs = {x["a"]: x["c"] for x in new["pages"][0]["columns"][0]["cells"]}
    assert cs == {"1:1:1": "乙", "1:1:2": "丙"}


def test_read_list_vol_and_header(tmp_path, monkeypatch):
    d = tmp_path / "data" / "verify_before_fill" / "T"
    d.mkdir(parents=True)
    (d / "a.tsv").write_text("\t".join(V.VERIFY_COLS) + "\n书\t07\t1:1:1\t5\t对位同才填\tr\ts\n书\t13\t1:1:2\t6\t先核再填\tr\ts\n", encoding="utf-8")
    monkeypatch.setattr(V, "verify_dir", lambda t: tmp_path / "data" / "verify_before_fill" / t)
    assert V.read_verify_list("T", "07") == {5: ("对位同才填", "r")}
    assert V.read_verify_list("T", 13) == {6: ("先核再填", "r")}
    assert V.read_verify_list("none", 7) == {}


def test_shipped_lists_parse():
    assert len(V.read_verify_list("988g89tszv", 7)) >= 2
    assert V.read_verify_list("988g25ri0x", 14)
