"""老事件的依据规则（GM3 12-27，GM4 定、总管同意）：表驱动，首发（is_unbacked_ai_char）与换包（merge_chars）都测。

  A. 事件没有合法 basis_class            → 无依据：首发留 □；换包书文是 □ 的格留 □，书文已有字的格保现字
  B. 有合法 basis_class、缺 routes／model／votes 等证据字段的老事件 → 照放（老事件不回查）
  C. 新写事件缺任一证据字段              → 写入守卫拒写（release_write_guard.wenyi_evidence_problem）
  D. 夹注半格                            → 另按 §25（ai_hold.jiazhu_ai_allowed）
"""
import json

import pytest

from guji_manager.launch import v01
from guji_manager.release_write_guard import wenyi_evidence_problem
from guji_manager.swap import booktext as B

CTX = {"L": "前文前文前", "R": "后文后文后"}
GOOD_ROUTES = [{"char": "太", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "太", "conf": "high", "model": "claude-opus-5-6"}]


def _row(key="1:1:3:3", basis="wenyi_majority", basis_class=None, extra=None):
    ex = {"basis": basis, **({"basis_class": basis_class} if basis_class else {}), **(extra or {})}
    return {"kind": "confirm", "unit": "cell", "u": 5, "value": "太", "cell_key": key, "extra": json.dumps(ex)}


def _mk(c):
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:3a", "c": c, "u": 5}]}]}]}


def _swap(row, cur):
    unb = {5: "太"} if v01.is_unbacked_ai_char(row, "太", 5, set()) else None
    new = _mk("太")
    B.merge_chars(_mk(cur), new, [{"old": "1:1:3a", "new": "1:1:3a", "kind": "对上"}], unbacked_ai=unb, backed_u={} if unb else {5: "太"}, held_ruling={})   # 依据＝事件合法（没被判无依据）才进 backed_u，同 swap 实流程
    return new["pages"][0]["columns"][0]["cells"][0]["c"]


# (说明, 事件行, 首发是否无依据, 换包书文□时的结果, 换包书文已有「大」时的结果)
CASES = [
    ("A 老事件无 basis_class（老 wenyi_majority，只有 votes）", _row(extra={"votes": {"太": 3}}), True, "□", "大"),
    ("A 老事件无 basis_class（老 wenyi_2lu，只有 note）", _row(basis="wenyi_2lu"), True, "□", "大"),
    ("B 有合法 basis_class、缺 routes／model／votes", _row(basis_class="文意"), False, "太", "大"),
    ("B 有合法 basis_class（整理本同字）、没有任何证据字段", _row(basis_class="整理本同字"), False, "太", "大"),
    ("B 有合法 basis_class、证据齐", _row(basis_class="文意", extra={"routes": GOOD_ROUTES, "model": "claude-sonnet-5-5"}), False, "太", "大"),
    ("D 夹注半格、有 basis_class 但没 ctx／§25", _row(key="1:1:3:3a", basis_class="文意"), True, "□", "大"),
    ("D 夹注半格、basis_class＋ctx＋两路 high＋整理本同字", _row(key="1:1:3:3a", basis="wenyi_2lu", basis_class="文意",
                                                    extra={"ctx": CTX, "ref": "太", "routes": GOOD_ROUTES}), False, "太", "大"),
]


@pytest.mark.parametrize("why,row,unbacked,cur_blank,cur_char", CASES, ids=[c[0] for c in CASES])
def test_launch_and_swap(why, row, unbacked, cur_blank, cur_char):
    assert v01.is_unbacked_ai_char(row, "太", 5, set()) is unbacked          # 首发
    assert _swap(row, "□") == cur_blank                                      # 换包：书文是 □
    assert _swap(row, "大") == cur_char                                      # 换包：书文已有字，任何档都保现字
    assert v01.is_unbacked_ai_char(row, "太", 5, {5}) is False               # 有人裁的不算无依据


@pytest.mark.parametrize("p,refused", [
    ({"basis": "wenyi_2lu", "model": "claude-sonnet-5-5", "routes": GOOD_ROUTES}, False),
    ({"basis": "wenyi_2lu", "routes": [{"char": "太", "conf": "high"}] * 2}, True),                    # C 缺 model
    ({"basis": "wenyi_2lu", "model": "claude-sonnet-5-5"}, True),                             # C 缺 routes
    ({"basis": "wenyi_majority", "model": "claude-sonnet-5-5", "routes": GOOD_ROUTES * 2, "votes": {"太": 3}}, False),
    ({"basis": "wenyi_majority", "model": "claude-sonnet-5-5", "routes": GOOD_ROUTES * 2}, True),   # C 缺 votes
])
def test_new_event_guard(p, refused):
    assert (wenyi_evidence_problem(p, "太") is not None) is refused
