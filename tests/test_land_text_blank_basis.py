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
