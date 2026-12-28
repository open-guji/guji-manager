"""load_ledger 册号归一（GM3 12-27：5 查不到 05 的账，误报无账）；查不到账要报错，不当无账。"""
import json

import pytest

from guji_manager import u_web_backfill as B


class _Conn:
    def __init__(self, rows):
        self.rows, self.seen = rows, None

    def read(self, sql, params):
        self.seen = params
        want = set(params[1:])
        return [], [(r,) for p, r in self.rows if p in want]


def _raw(book):
    return json.dumps({"id": f"uid-{book}-p0001-x", "kind": "uid_ledger", "v": 1, "ts": "t", "src": "advance", "by": "x", "book": book,
                       "page": 1, "target": {"book": book}, "cells_sha": "a+b", "map": {f"{book}:1:1:1": 1}, "lineage": []})


def test_spellings_tried_and_found():
    c = _Conn([("feedback/uid/05.jsonl", _raw("05"))])
    B.load_ledger(c, "ws", "5")
    assert {"feedback/uid/5.jsonl", "feedback/uid/05.jsonl", "feedback/uid/005.jsonl"} <= set(c.seen[1:])


def test_missing_ledger_raises():
    with pytest.raises(LookupError):
        B.load_ledger(_Conn([]), "ws", "5")
