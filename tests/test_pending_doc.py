import io
import json

import pytest

from guji_manager import pending_doc as P


class _R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _op(body, seen=None):
    def op(req, timeout=0):
        if seen is not None:
            seen.append(req)
        return _R(json.dumps(body).encode())
    return op


def test_found_false_becomes_empty_cells(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "t")
    d = P.fetch_pending_doc("b", "001", src="x/y", opener=_op({"found": False}))
    assert d["found"] is False and d["cells"] == []


def test_headers_and_url(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "t")
    seen = []
    d = P.fetch_pending_doc("b", "001", src="x/y", script="s", opener=_op({"cells": [{"cell": "1:1:1"}]}, seen))
    r = seen[0]
    assert d["found"] is True and "pending-doc?book=b&vol=001" in r.full_url
    assert r.get_header("X-guji-src") == "x/y" and r.get_header("User-agent") == "s"


def test_read_failure_raises_not_empty(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "t")
    def bad(req, timeout=0):
        raise OSError("503")
    with pytest.raises(P.PendingDocError):
        P.fetch_pending_doc("b", "001", src="x/y", opener=bad)
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ"); monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)
    with pytest.raises(P.PendingDocError):
        P.fetch_pending_doc("b", "001", src="x/y")


def test_vol_of():
    assert P.vol_of("96mid1ogzk", 5) == "05" and P.vol_of("995ejelvk0", 5) == "005"


def test_fetch_pending_doc_n_tries_other_vol_widths(monkeypatch):
    """史記册号两位：vol_of 给三位读成 found:false 不能当成没有待审（12-24 SJ）。"""
    from guji_manager import pending_doc as D
    D._WIDTH_SEEN.clear()
    calls = []

    def fake(book, vol, **kw):
        calls.append(vol)
        return {"found": vol == "03", "cells": [{"cell": "1:1:1"}] if vol == "03" else []}
    monkeypatch.setattr(D, "fetch_pending_doc", fake)
    d = D.fetch_pending_doc_n("988g3f0wsu", 3)
    assert d["found"] and d["vol"] == "03" and d["cells"] and calls == ["003", "03"]
    calls.clear()
    D.fetch_pending_doc_n("988g3f0wsu", 4)          # 记住位数，第二次直接两位
    assert calls[0] == "04"
    assert D.fetch_pending_doc_n("x", 9)["found"] is False
