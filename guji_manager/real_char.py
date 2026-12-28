"""书文「是不是真字」的统一判断（GM2 12-28，总管令）：换包有字变空、排除名单失效、无字保护、换包自查共用这一处，别各写一套。

占位＝□〓▣、空白（半角／全角空格、制表）、空串／None。**私用区字符（U+E000–F8FF、15／16 平面如 U+10C000）是我们自造字的真字，不是占位**
（全唐文 007 u12862 等）。注意：整理本／参校本一侧的「私用码＝缺字占位」（release_write_guard、ai_basis、refgap）是另一回事——那是外来文本的占位，不在此列。
○ 是阙文记号：默认也算真字（换包保护要护它）；导出读名单那一路（figures._real_shape）把它当占位，用 ``circle_is_placeholder=True``。
本模块不 import 任何东西，谁都能用。"""
from __future__ import annotations

PLACEHOLDERS = frozenset("□〓▣ \u3000\t")
CIRCLE = "○"


def is_real_char(c, *, circle_is_placeholder: bool = False) -> bool:
    """c（可以是多字串）里有任何一个字符不是占位 → 真字。"""
    if not c:
        return False
    skip = PLACEHOLDERS | ({CIRCLE} if circle_is_placeholder else frozenset())
    return any(ch not in skip for ch in str(c))
