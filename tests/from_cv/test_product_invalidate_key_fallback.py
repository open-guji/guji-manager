# -*- coding: utf-8 -*-
"""`product_invalidate`：`book`/`page` 空时从 `key` 反解（2026-09-21）。

写入方多半不填这两个字段——bxgb 实测 1,558 条 cell 事件里 822 条（53%）都是 None，
而 `key` 一直是完整的 `<book>:<页>:<列>:<格>`。不兜底的话过半人裁**不触发产物失效**：
裁决进了库、`seed_admit` 不知道、待审列表照旧端出那张卡。

`review/verdict_view.decided_cells` 早就按 key 前缀认书了，这里是补上同一条兜底。
"""
from __future__ import annotations

from guji_manager.feedback.consumers import product_invalidate
from open_guji_cv.feedback.events import EventTarget, make_event
from guji_manager.feedback.routes import Destination


def _ev(key: str, *, book=None, page=None, seq=1):
    return make_event("b", seq, "confirm",
                      EventTarget(step="seed_admit", unit="cell", key=key,
                                  book=book, page=page),
                      {"v": "confirm", "shape": "別"}, source_format="server")


def _pairs(*evs):
    return [(e, Destination(consumer="product_invalidate", extra={"step": "seed_admit"})) for e in evs]


def test_falls_back_to_key_when_book_page_missing():
    res = product_invalidate(_pairs(_ev("bxgb:10:11:1")), dry_run=True)
    assert res.added == 1 and not res.errors, res.errors


def test_explicit_book_page_still_win():
    res = product_invalidate(_pairs(_ev("bxgb:10:11:1", book="bxgb", page=10)), dry_run=True)
    assert res.added == 1 and not res.errors


def test_same_page_deduped():
    """同一页多条裁决只失效一次。"""
    res = product_invalidate(_pairs(_ev("bxgb:10:11:1", seq=1),
                                    _ev("bxgb:10:11:2", seq=2),
                                    _ev("bxgb:11:1:1", seq=3)), dry_run=True)
    assert res.added == 2, "p10 两条应合成一次，p11 另算一次"


def test_unparseable_key_is_reported_not_silently_dropped():
    res = product_invalidate(_pairs(_ev("garbage")), dry_run=True)
    assert res.added == 0 and res.skipped == 1
    assert "反解不出" in res.errors[0]


def test_details_list_each_page_with_events_and_u(tmp_path):
    """dry-run 逐条列册、步、页、事件、u、本机有无产物（GM2 12-05，MJ 问 70 条作废什么）。"""
    from open_guji_cv.products.store import ProductStore

    def _evu(key, u, seq):
        return make_event("b", seq, "confirm",
                          EventTarget(step="seed_admit", unit="cell", key=key),
                          {"v": "confirm", "shape": "別", "u": u}, source_format="server")

    st = ProductStore(tmp_path)
    res = product_invalidate(_pairs(_evu("bxgb:10:11:1", 7, 1), _evu("bxgb:10:11:2", 8, 2),
                                    _evu("bxgb:11:1:1", 9, 3)), product_store=st, dry_run=True)
    assert res.added == 2
    rows = res.to_dict()["details"]
    assert [(r["book"], r["page"], r["u"], len(r["events"])) for r in rows] == \
        [("bxgb", rows[0]["page"], [7, 8], 2), ("bxgb", rows[1]["page"], [9], 1)]
    assert all(r["step"] == "char_decide" and r["has_product"] == [] and not r["already_invalidated"]
               for r in rows)
    assert not (tmp_path / "bxgb").exists(), "dry-run 不该写产物库"


def _seed(st, book, step, page):
    """在产物库里放一条这页的 manifest 条目（只要 get 得到）。"""
    from open_guji_cv.core.spec import page_key
    from open_guji_cv.products.manifest import ManifestEntry
    st.manifest(book, step).put(ManifestEntry(key=page_key(page), fingerprint="fp"))


def _ev_row(key, seq=1):
    return make_event("b", seq, "confirm", EventTarget(step="row_segment", unit="cell", key=key),
                      {"v": "confirm"}, source_format="server")


def _rows(*evs):
    return [(e, Destination(consumer="product_invalidate", extra={"step": "row_segment"})) for e in evs]


def test_leading_zero_book_maps_to_product_dir(tmp_path):
    """key 写 `02`、产物目录是 `2`（脉经 keep-human-20261204）：真跑要标到 `2` 上，不算 skipped。"""
    from open_guji_cv.products.store import ProductStore
    st = ProductStore(tmp_path)
    _seed(st, "2", "row_segment", 64)
    res = product_invalidate(_rows(_ev_row("02:64:11:8"), _ev_row("2:64:3:1", 2)), product_store=st)
    assert (res.added, res.skipped) == (1, 0), res.to_dict()
    assert res.details[0]["book"] == "2" and len(res.details[0]["events"]) == 2
    from open_guji_cv.core.spec import page_key
    assert ProductStore(tmp_path).manifest("2", "row_segment").get(page_key(64)).invalidated


def test_no_merge_for_letters_or_other_numbers(tmp_path):
    """带字母册名不动；三位册号只配数值相等的；`2` 与 `02` 并存时不猜。"""
    from open_guji_cv.products.store import ProductStore
    from guji_manager.feedback.consumers import _product_book
    for d in ("2", "102", "vol02", "7", "07"):
        (tmp_path / d).mkdir()
    st = ProductStore(tmp_path)
    assert _product_book(st, "02", {}) == "2"
    assert _product_book(st, "002", {}) == "2"
    assert _product_book(st, "102", {}) == "102"
    assert _product_book(st, "0102", {}) == "102"
    assert _product_book(st, "vol2", {}) == "vol2"
    assert _product_book(st, "02a", {}) == "02a"
    assert _product_book(st, "7", {}) == "7", "原名目录在就用原名"
    assert _product_book(st, "007", {}) == "007", "7 与 07 并存，不猜"
    assert _product_book(st, "05", {}) == "05", "没有对得上的目录照原名"


# ── 两道闸（GM4 12-22）：出过 v0.1 的册不标；一次要标的页数超限整次停下 ──────────────

def test_gate_a_frozen_vol_not_marked_but_counted_skipped():
    res = product_invalidate(_pairs(_ev("bxgb:10:11:1"), _ev("other:3:1:1", seq=2)), dry_run=True, frozen_vols=["bxgb"])
    assert res.added == 1 and res.skipped == 1 and not res.errors
    assert any(d.get("frozen") and d["by_book"] == {"bxgb": 1} for d in res.to_dict()["details"])


def test_gate_a_vol_names_ignore_leading_zero():
    res = product_invalidate(_pairs(_ev("02:10:11:1")), dry_run=True, frozen_vols=["2"])
    assert res.added == 0 and res.skipped == 1


def test_gate_b_stops_whole_run_and_names_vols(tmp_path):
    from open_guji_cv.products.store import ProductStore
    evs = [_ev(f"bxgb:{p}:1:1", seq=p) for p in range(1, 6)] + [_ev("zz:1:1:1", seq=9)]
    st = ProductStore(tmp_path)
    res = product_invalidate(_pairs(*evs), product_store=st, dry_run=False, frozen_vols=[], max_pages=3)
    assert res.errors and "超过上限 3" in res.errors[0] and "bxgb册 5 页" in res.errors[0] and "zz册 1 页" in res.errors[0]
    assert res.added == 0
    assert not (tmp_path / "bxgb").exists(), "闸停下时不能标任何页"


def test_gate_b_allow_many_passes():
    evs = [_ev(f"bxgb:{p}:1:1", seq=p) for p in range(1, 6)]
    res = product_invalidate(_pairs(*evs), dry_run=True, frozen_vols=[], max_pages=3, allow_many=True)
    assert res.added == 5 and not res.errors
