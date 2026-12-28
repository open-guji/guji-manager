"""全唐文 647 格 user-authorized/AGY 批暂缓（协调者 12-28，GM2 1844/1846）：读口排除（不当人裁）＋书文现字冻结（两头不动）。"""
import pytest

from guji_manager import account_registry as AR
from guji_manager import char_freeze as CF
from guji_manager import decisions_client as DC
from guji_manager import land_web as L

WS, BATCH = "995ejelvk0", "H-qtw-r14-promote-1228"


def _char(cells):
    return {"pages": [{"columns": [{"cells": [{"a": a, "u": u, "c": c} for a, u, c in cells]}]}]}


def test_registry_has_hold_row_and_freeze_list_matches():
    assert BATCH in AR.batch_holds("human_batch_hold", WS)
    assert not AR.batch_holds("human_batch_hold", "988g89tszv")
    fz = CF.load(WS)
    big = {k: v for k, v in fz.items() if v[1].startswith("2026-12-28")}   # 另有 12-23 认不出 5 格的小批（12-28 加）
    assert len(big) == 647 and all(len(v[0]) >= 1 for v in big.values()) and len(fz) == 647 + 5


def test_reads_drop_held_batch_human_rows_only(monkeypatch):
    rows = [{"id": "a", "batch": BATCH, "level": "human"}, {"id": "b", "batch": BATCH, "level": "ai"}, {"id": "c", "batch": "other", "level": "human"}]
    got = DC.DecisionsClient._drop_held(WS, rows)
    assert [r["id"] for r in got] == ["b", "c"]                       # 只排除暂缓批的 human 行
    assert DC.DecisionsClient._drop_held("other-ws", rows) == rows


def test_human_by_book_u_skips_held_batch(monkeypatch):
    rows = [{"id": "a", "u": 5, "ts": "2026-12-28T09:52:00Z", "book": "064", "k": "064:1:1:1", "shape": "簪", "v": "confirm", "batch": BATCH},
            {"id": "b", "u": 5, "ts": "2026-12-01T00:00:00Z", "book": "064", "k": "064:1:1:1", "shape": "替", "v": "confirm", "batch": "other"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [dict(r) for r in rows])
    monkeypatch.setattr(L, "book_names", lambda db, ws: ["064"])
    assert L.human_by_book_u(None, WS)[("064", 5)]["shape"] == "替"            # 最新人裁回到用户原来的票
    assert L.human_by_book_u(None, "other-ws")[("064", 5)]["shape"] == "簪"


def test_freeze_blocks_changes_but_not_unchanged_or_other_cells(monkeypatch):
    monkeypatch.setattr(CF, "load", lambda ws: {("64", 5): ("簪", "2026-12-28T09:52:45Z")} if ws == WS else {})
    old = _char([("1:1:1", 5, "簪"), ("1:1:2", 6, "甲")])
    # 冻结格被改（AI／读者票／旧人裁回落）→ 拒
    why = CF.guard_write(WS, "064", old, _char([("1:1:1", 5, "替"), ("1:1:2", 6, "甲")]), newer=lambda *a: None)
    assert why and "冻结" in why and "u5" in why
    # 没改冻结格、改了别的格 → 过
    assert CF.guard_write(WS, "064", old, _char([("1:1:1", 5, "簪"), ("1:1:2", 6, "乙")]), newer=lambda *a: None) is None
    # 别的 ws 不受影响
    assert CF.guard_write("988g89tszv", "064", old, _char([("1:1:1", 5, "替")]), newer=lambda *a: None) is None


def test_freeze_allows_user_vote_after_batch(monkeypatch):
    monkeypatch.setattr(CF, "load", lambda ws: {("64", 5): ("簪", "2026-12-28T09:52:45Z")})
    old = _char([("1:1:1", 5, "簪")])
    new = _char([("1:1:1", 5, "替")])
    assert CF.guard_write(WS, "064", old, new, newer=lambda ws, vol, u, since: "替") is None      # 批之后用户新点的就是「替」
    assert CF.guard_write(WS, "064", old, new, newer=lambda ws, vol, u, since: "他") is not None   # 新点的是别的字，不是这次要改的
    def boom(*a):
        raise RuntimeError("库连不上")
    assert "查不到" in CF.guard_write(WS, "064", old, new, newer=boom)                             # 查不到库＝拒，不当没有


def test_freeze_list_unreadable_blocks_but_no_hold_means_free(monkeypatch):
    def boom(ws):
        raise OSError("没有冻结清单")
    monkeypatch.setattr(CF, "load", boom)
    old, new = _char([("1:1:1", 5, "簪")]), _char([("1:1:1", 5, "替")])
    assert "冻结清单读不出" in CF.guard_write(WS, "064", old, new)                   # 有暂缓批但清单读不出：拒
    monkeypatch.setattr(AR, "batch_holds", lambda *a, **k: set())
    assert CF.guard_write(WS, "064", old, new) is None                              # 没有暂缓批：放开


def test_to_land_rows_drops_held_batch(monkeypatch):
    from guji_manager import decision_consume as DCo

    class FakeDC:
        def to_land(self, ws, book):
            return [{"id": "a", "batch": BATCH, "level": "human", "book": book}, {"id": "b", "batch": "x", "level": "human", "book": book}]
    monkeypatch.setattr(DCo, "ws_books", lambda db, ws: ["064"])
    got = DCo.to_land_rows(None, FakeDC(), WS, ["064"], "064")
    assert [r["id"] for r in got] == ["b"]
