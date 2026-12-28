# -*- coding: utf-8 -*-
"""页型决定出字与落字规则（GM2 12-28，GUJI-872：用户 12-27 20:36 PST 答「出字」；卷题页、官衔页都出字、但要标明页型）。

原则（用户 12-17、12-24）：整套书配置统一，不按书开关；特殊页识别成页型，页型决定走哪套算法和规则。本模块是**规则表**，
键是页型（册 yaml ``page_kinds`` 点名的 juanti／guanxian…），不是书、不是册、不是一堆独立开关。

规则（字段含义）：
- ``land_new``：新包新增格怎么落。``blank_unless_basis``＝新增格的包字这次不落、写 □ 挂待审，除非这格已有人裁／读者票（受保护）；
  机器首选字再多也不算依据。字由书线看图或另走的依据（如 CV0 定的固定写法）补。
- ``changed_char``：书文已有字的格，包给另一个字：保书文（全书通用的「保现字门」，不按页型分，这里不重复）。
- ``pending``：□ 格进待审（由换包后的 pending 流程开卡）。

只对 ``land_new`` 生效的页：
  juanti（卷题页，只有 1–2 列有字）、guanxian（官衔页：欽定四庫全書＋校官衔名）。
这两类页里很多字是少见的人名、衔名，机器首选字不可靠（史記 05 p1：56 格里机器首选 48 对、8 错）。
"""
from __future__ import annotations

POLICY: dict[str, dict] = {
    "juanti": {"land_new": "blank_unless_basis", "pending": True},
    "guanxian": {"land_new": "blank_unless_basis", "pending": True},
}


def kind_pages(cfg: dict | None) -> dict[str, set[int]]:
    """册生效配置里 ``page_kinds`` 点名的、在 POLICY 里有规则的页型 → 页号集合。"""
    from .ops.table_todo import expand
    pk = (cfg or {}).get("page_kinds") or {}
    out: dict[str, set[int]] = {}
    for kind, rule in POLICY.items():
        if rule.get("land_new") and pk.get(kind):
            out[kind] = expand(pk[kind])
    return out


def blank_pages(cfg: dict | None) -> dict[int, str]:
    """{页号: 页型}：这些页的新增格不落机器字。"""
    out: dict[int, str] = {}
    for kind, pages in kind_pages(cfg).items():
        for p in pages:
            out[p] = kind
    return out
