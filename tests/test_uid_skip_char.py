"""`uid advance --skip-char-suspect`：整页字对不上的页单独停下，其余页照常入账（来信 #204）。"""
from __future__ import annotations

import pytest

from guji_manager import uid
from guji_manager.uid import char_gate, source
from guji_manager.uid.ledger import Ledger, verify

from test_uid import B, Cell, FakeStore, _char_cord, col, fb  # noqa: F401


def _setup(monkeypatch):
    char, cord = _char_cord({1: col(1, 1, "天地"), 2: col(2, 1, "玄黃")})
    uid.init_from_book_text(B, char, cord)
    cuts = {p: [Cell(c.id, c.box, c.c) for c in col(p, 1, t)] for p, t in ((1, "天地"), (2, "玄黃"))}
    boxes = {p: {c.id: [c.box[0], c.box[1], c.box[2] - c.box[0], c.box[3] - c.box[1]] for c in v} for p, v in cuts.items()}
    monkeypatch.setattr(source, "product_pages", lambda store, book: [1, 2])
    monkeypatch.setattr(source, "cells_sha", lambda store, book, pg: f"sha{pg}+p")
    monkeypatch.setattr(source, "from_products",
                        lambda store, book, pg, with_chars=True: source.PageCut(pg, f"sha{pg}+p", cuts[pg], boxes[pg]))
    monkeypatch.setattr(char_gate, "bad_page", lambda line, cut, text: (9, 10, ["1:1:1 u1 旧天新地"]) if int(line["page"]) == 1 else None)


def test_default_stops_whole_volume(fb, monkeypatch):  # noqa: F811
    _setup(monkeypatch)
    before = len(Ledger.load(B).lines)
    with pytest.raises(char_gate.CharMismatch):
        uid.advance(B, FakeStore(), booktext=None)
    assert len(Ledger.load(B).lines) == before


def test_skip_stops_only_that_page(fb, monkeypatch):  # noqa: F811
    _setup(monkeypatch)
    r = uid.advance(B, FakeStore(), booktext=None, skip_char_suspect=True)
    assert list(r["char_suspect"]) == [1] and r["entered"] == 1
    led = Ledger.load(B)
    assert led.page(1).get("cells_sha") != "sha1+p" and led.page(2)["cells_sha"] == "sha2+p"
    assert verify(led) == []
