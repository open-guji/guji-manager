"""guji live-check 的纯函数（GM4 12-06）。"""
import json
from guji_manager import live_check as L


def test_page_count():
    assert L.page_count("1-68") == 68 and L.page_count("5") == 1 and L.page_count("1-3,7-9") == 6
    assert L.page_count(None) is None and L.page_count("abc") is None


def _get(table):
    return lambda url, timeout=30: table.get(url, (404, b""))


CH = {"n": 1, "file": "1", "char_file": "1.char.json", "cord_file": "1.cord.json", "pages": "1-3", "text_version": "0.1.0"}
OKFILES = {"index.json", "1.char.json", "1.cord.json"}


def _tbl(k=3):
    return {L.MANIFEST.format(text_id="x", vol="01"): (200, json.dumps({"items": [0] * k}).encode()),
            }


def _pending(text_id, vol):
    return {"found": True, "cells": [1, 2]} if vol == "001" else {"found": False, "cells": []}


def test_all_ok():
    r = L.check_vol("x", CH, {"chapters": [{"n": 1, "text_version": "0.1.0"}]}, OKFILES, _get(_tbl()), _pending)
    assert all(ok for _, ok, _ in r), r


def test_only_in_dev():
    r = L.check_vol("x", CH, None, set(), _get(_tbl()), _pending)
    assert not r[0][1] and "只在 dev" in r[0][2]


def test_missing_files_and_chapter():
    r = L.check_vol("x", CH, {"chapters": []}, {"index.json"}, _get(_tbl()), _pending)
    assert not r[0][1] and "缺文件" in r[0][2] and "没登记" in r[0][2]


def test_manifest_short_and_missing():
    r = L.check_vol("x", CH, {"chapters": [{"n": 1}]}, OKFILES, _get(_tbl(k=2)), _pending)
    assert not dict((n, ok) for n, ok, _ in r)["manifest"]
    r = L.check_vol("x", CH, {"chapters": [{"n": 1}]}, OKFILES, _get({}))
    d = {n: ok for n, ok, _ in r}
    assert not d["manifest"] and not d["site"]
