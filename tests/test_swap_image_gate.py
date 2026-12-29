"""页图上线闸：新页表版没有旁车和书影账、或整页图摆不对，不许上线书文（GM 12-28，后汉书错图）。"""
import pytest

from guji_manager.datastore import cos_tier as C
from guji_manager.datastore import pagemeta as PM
from guji_manager.swap import image_gate as IG


def _table(rev, shas, status="final"):
    return {"book_id": "bk", "vol": "vol01", "rev": rev, "status": status,
            "pages": [{"seq": f"{i:04d}", "page": i, "sha256": s} for i, s in shas.items()]}


def _cord(shas, cells=({"a": "x"},)):
    return {"book_id": "bk", "volume": 1, "pages": [{"page": i, "image": {"sha256": s}, "cells": list(cells)} for i, s in shas.items()]}


@pytest.fixture
def lib(monkeypatch):
    """假库：tables／metas／leds 按 rev 放。"""
    from guji_manager._cv import sources as S
    db = {"tables": {1: _table(1, {1: "a", 2: "b"})}, "metas": {}, "leds": {}}
    monkeypatch.setattr(S, "revisions", lambda src, b, v: sorted(db["tables"]))
    monkeypatch.setattr(S, "read_table", lambda src, b, v, rev=None, **kw: db["tables"][rev])
    monkeypatch.setattr(PM, "read_pagemeta", lambda src, b, v, rev, **kw: db["metas"].get(rev))
    monkeypatch.setattr(C, "read_ledger", lambda src, b, v, rev: db["leds"].get(rev))
    return db


def _check(old, new, al=1.0, monkeypatch=None, **kw):
    if monkeypatch:
        monkeypatch.setattr(IG, "_binarize", lambda png: png)
        monkeypatch.setattr(C, "ink_scores", lambda png, data, m, *a: (al, al))
    return IG.check(old, new, src=object(), get=kw.get("get", lambda k: b"x"), page_png=lambda t, s: b"p")


def _publish(db, rev, pages=("0001", "0002")):
    sha = PM.table_sha(db["tables"][rev])
    db["metas"][rev] = {"table_sha256": sha}
    db["leds"][rev] = {"table_sha256": sha, "pages": {s: {"key": f"k/{s}", "matrix": [1, 0, 0, 0, 1, 0, 0, 0, 1]} for s in pages}}


def test_unchanged_pages_are_not_checked():
    c = _cord({1: "a"})
    assert IG.check(c, c, src=None) == []          # 不联网


def test_r001_images_pass_without_ledger(lib):
    assert _check(None, _cord({1: "a", 2: "b"})) == []


def test_new_rev_without_sidecar_and_ledger_blocks(lib):
    lib["tables"][2] = _table(2, {1: "a", 2: "B2"})
    out = _check(_cord({1: "a", 2: "b"}), _cord({1: "a", 2: "B2"}))
    assert len(out) == 1 and "r002" in out[0] and "旁车" in out[0] and "书影账" in out[0]


def test_text_still_on_r001_image_needs_nothing(lib):
    lib["tables"][2] = _table(2, {1: "a", 2: "b"})
    lib["tables"][3] = _table(3, {1: "a", 2: "B3"})          # 最新版换了图，书文还是首版那张
    assert _check(None, _cord({1: "a", 2: "b"})) == ["bk/01 r003 没有对得上这版页表的页面范围旁车（guji start source pagemeta）、国内书影账（guji start source cos-tier --upload）；涉及 1 页：[1]"]


def test_new_rev_with_both_and_aligned_passes(lib, monkeypatch):
    lib["tables"][2] = _table(2, {1: "a", 2: "B2"})
    _publish(lib, 2)
    assert _check(_cord({1: "a", 2: "b"}), _cord({1: "a", 2: "B2"}), monkeypatch=monkeypatch) == []


def test_misplaced_recrop_blocks(lib, monkeypatch):
    lib["tables"][2] = _table(2, {1: "a", 2: "B2"})
    _publish(lib, 2)
    out = _check(_cord({1: "a", 2: "b"}), _cord({1: "a", 2: "B2"}), al=0.4, monkeypatch=monkeypatch)
    assert len(out) == 1 and "摆位 0.40" in out[0]


def test_page_without_cells_is_not_compared(lib, monkeypatch):
    lib["tables"][2] = _table(2, {1: "a", 2: "B2"})
    _publish(lib, 2)
    assert _check(_cord({1: "a", 2: "b"}), _cord({1: "a", 2: "B2"}, cells=()), al=0.0, monkeypatch=monkeypatch) == []


def test_binarize_keeps_paper_colour_out_of_ink():
    import io

    from PIL import Image
    im = Image.new("L", (40, 40), 170)          # 彩色扫描的纸：灰度低于固定阈值 200
    im.paste(30, (10, 10, 20, 20))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    out = Image.open(io.BytesIO(IG._binarize(buf.getvalue())))
    assert out.getpixel((0, 0)) == 255 and out.getpixel((15, 15)) == 0


def test_missing_online_object_and_ledger_entry(lib, monkeypatch):
    lib["tables"][2] = _table(2, {1: "A2", 2: "B2"})
    _publish(lib, 2, pages=("0002",))
    out = _check(_cord({1: "a", 2: "b"}), _cord({1: "A2", 2: "B2"}), monkeypatch=monkeypatch, get=lambda k: None)
    assert any("没有这 1 页" in x for x in out) and any("线上取不到" in x for x in out)


def test_image_in_no_table_blocks(lib):
    out = _check(None, _cord({1: "zz"}))
    assert len(out) == 1 and "不在任何一版页表" in out[0]


def test_stale_ledger_for_other_table_blocks(lib):
    lib["tables"][2] = _table(2, {1: "a", 2: "B2"})
    _publish(lib, 2)
    lib["leds"][2]["table_sha256"] = "old"
    out = _check(_cord({1: "a", 2: "b"}), _cord({1: "a", 2: "B2"}))
    assert len(out) == 1 and "书影账" in out[0] and "旁车（" not in out[0]


def test_read_failure_blocks_and_waive_lets_through(lib, monkeypatch):
    from guji_manager import waive as W
    from guji_manager._cv import sources as S
    monkeypatch.setattr(S, "_client", lambda: object())

    def boom(*a):
        raise OSError("no net")
    monkeypatch.setattr(S, "revisions", boom)
    assert "读不到" in IG.block(None, _cord({1: "a"}))
    monkeypatch.setattr(W, "reason", lambda g: "看过图确认一一对应" if g == "swap_image_waive" else "")
    assert IG.block(None, _cord({1: "a"})) is None


def test_exempt_book_needs_sidecar_but_no_ledger_and_still_checks_alignment(lib, monkeypatch):
    lib["tables"][2] = _table(2, {1: "a", 2: "B2"})
    monkeypatch.setattr(IG, "_no_ledger", lambda b: "原因" if b == "bk" else None)
    monkeypatch.setattr(C, "resolve_width", lambda t, *a: (1600, "缺省"))
    monkeypatch.setattr(C, "plan", lambda t, m, w: ({}, {s: {"key": f"k/{s}", "matrix": [1] * 9} for s in ("0001", "0002")}))
    old, new = _cord({1: "a", 2: "b"}), _cord({1: "a", 2: "B2"})
    assert "旁车" in _check(old, new)[0] and "书影账" not in _check(old, new)[0]
    lib["metas"][2] = {"table_sha256": PM.table_sha(lib["tables"][2])}
    assert _check(old, new, monkeypatch=monkeypatch) == []
    assert "摆位 0.40" in _check(old, new, al=0.4, monkeypatch=monkeypatch)[0]
