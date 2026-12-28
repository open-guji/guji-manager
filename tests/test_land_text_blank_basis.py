"""guji land 路径也走夹注 □ 依据规则（GM4 12-28 复核）：夹注 □、只有包字、没有裁定 → 留 □；读不到裁定同样从严。"""
import inspect

from guji_manager import land_text
from guji_manager.swap import booktext as B


def test_land_text_passes_basis_args_to_merge_chars():
    src = inspect.getsource(land_text)
    for k in ("strict_blank=", "unbacked_ai=", "backed_u=", "held_ruling="):
        assert k in src.split("B.merge_chars(")[1].split("filled =")[0], k


def test_backed_u_empty_when_rulings_unreadable():
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1a", "c": "□", "u": 5}]}]}]}
    assert B._backed_u(old, None, None) == {}                         # 读不到 ai_hold：空表＝夹注 □ 全留
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1a", "c": "太", "u": 5}]}]}]}
    B.merge_chars(old, new, [{"old": "1:1:1a", "new": "1:1:1a", "kind": "对上"}], backed_u=B._backed_u(old, None, None), held_ruling={})
    assert new["pages"][0]["columns"][0]["cells"][0]["c"] == "□"


def test_stop_list_unreadable_is_not_swallowed_as_unread_rulings():
    """GM4 12-28：停落名单读不出时 load_ai_hold 抛 StopListUnreadable，land_text 不吞（直接停）；其它读不到才算 rulings_unread。"""
    src = inspect.getsource(land_text)
    seg = src.split("B.load_ai_hold(")[1].split("rulings_unread =")[0]
    assert "except B.StopListUnreadable" in seg and seg.index("except B.StopListUnreadable") < seg.index("except (SystemExit, Exception)")
    assert issubclass(B.StopListUnreadable, SystemExit)


def test_load_ai_hold_raises_when_stop_list_unreadable(monkeypatch):
    from guji_manager import land_stop as ls

    class DC:
        def rows_page(self, *a, **k):
            return [], 0, False
    monkeypatch.setattr(ls, "active", lambda: True)
    monkeypatch.setattr(ls, "BOOKS", {"脉经": "99k3i35yww"})
    monkeypatch.setattr(ls, "load", lambda: (set(), set(), "停落名单读不出"))
    import pytest
    with pytest.raises(B.StopListUnreadable):
        B.load_ai_hold("99k3i35yww", "02", {"pages": []}, client=DC())


def test_nonchar_ruled_blank_is_kept_without_env_switch(monkeypatch):
    """用户答过无字／非字的格：书文 □、新包有字 → 保 □（保护一直开，不依赖 GUJI_SWAP_NONCHAR_HOLD）；书文已有字的不动（认不出新口径）。"""
    monkeypatch.delenv("GUJI_SWAP_NONCHAR_HOLD", raising=False)

    def mk(c1, c2):
        return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": c1, "u": 5}, {"a": "1:1:2", "c": c2, "u": 6}]}]}]}
    old, new = mk("□", "甲"), mk("太", "乙")
    rows = [{"old": "1:1:1", "new": "1:1:1", "kind": "对上"}, {"old": "1:1:2", "new": "1:1:2", "kind": "对上"}]
    rep = B.merge_chars(old, new, rows, nonchar={"1:1:1", "1:1:2"}, backed_u={}, held_ruling={})
    cells = {x["a"]: x["c"] for x in new["pages"][0]["columns"][0]["cells"]}
    assert cells["1:1:1"] == "□" and [r[0] for r in rep["nonchar_keep"]] == ["1:1:1"]       # □ 的不填
    assert cells["1:1:2"] != "太" and "nonchar_keep" in rep                                    # 有字的格不走这条（交给保书文等原规则）
