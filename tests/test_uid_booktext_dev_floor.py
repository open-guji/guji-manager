"""发号下限同时取 book-text 的 dev 和 main（12-22 撤回换包发号撞号后补）：取不到 dev 就停。"""
import json

import pytest

from guji_manager.uid import booktext as BT


def _char(u_max):
    return json.dumps({"u_max": u_max, "pages": [{"page": 1, "columns": [{"cells": [{"a": "1:1:1", "u": u_max, "c": "字"}]}]}]}).encode()


def test_remote_floor_takes_max_of_dev_and_main(monkeypatch):
    monkeypatch.delenv("GUJI_BOOK_TEXT_RAW", raising=False)

    def fake(rel, timeout=30, *, base=None, strict=False):
        if rel.endswith("cord.json"):
            return None
        return _char(30713 if base else 30594)
    monkeypatch.setattr(BT, "_fetch", fake)
    char, _, _ = BT._remote("988g89tszv", "031", "default")
    assert BT.from_char(char, None).floor() == 30713


def test_remote_dev_unreadable_raises(monkeypatch):
    monkeypatch.delenv("GUJI_BOOK_TEXT_RAW", raising=False)

    def fake(rel, timeout=30, *, base=None, strict=False):
        if base and strict:
            raise BT.BookTextUnreadable("net")
        return None if rel.endswith("cord.json") else _char(100)
    monkeypatch.setattr(BT, "_fetch", fake)
    with pytest.raises(BT.BookTextUnreadable):
        BT._remote("988g89tszv", "031", "default")
