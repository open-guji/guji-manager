"""整页清零闸（GM2 12-24，CV0 令；所有书通用）：

1. ``zeroed_pages(old, new, skip)``：旧书文这页有真字、新书文这页一个真字都没有（页缺或全是占位）→ 拦。写书文的统一入口 ``do_book`` 在落盘前调它
   （换包已保旧页；收单／land-web／人手路径过去没有这一闸，这里补上）；也给 ``guji page-zero-check`` 查两个提交之间的差。
2. ``pack_missing_pages(pack, book, skip)``：正文页的包（char.json）这页有真字、书文这页没有 → 拦（漏落整页）。给 ``guji page-zero-check --pack``。
3. ``skip``＝册配置 ``text_skip_pages``（重复半叶等，本就不出正文）：这几页放过，不是缺页、不要恢复。全唐文 058／059／061 的 44 页就是这类。
真字＝不是 □〓▣ 与空白的字；一页 1 个真字就算有。放行：环境变量 ``--waive zero_page_waive=<理由>``（落盘前闸）；``--waive`` 同。
"""
from __future__ import annotations
from . import waive as _waive

import os
import re

_CELL = re.compile(r"^(-?\d+):(-?\d+):(\d+)(\D*)$")
NOT_TEXT = set("□〓▣ 　")


def real_by_page(char: dict | None) -> dict[int, list[tuple[str, str]]]:
    """{页: [(格号, 字)]}，只含真字格。"""
    out: dict[int, list[tuple[str, str]]] = {}
    for pg in (char or {}).get("pages") or []:
        try:
            p = int(pg.get("page"))
        except (TypeError, ValueError):
            continue
        for col in pg.get("columns") or []:
            for cell in col.get("cells") or []:
                c = cell.get("c")
                if isinstance(c, str) and c and c not in NOT_TEXT:
                    out.setdefault(p, []).append((str(cell.get("a")), c))
    return out


def zeroed_pages(old: dict | None, new: dict | None, skip=frozenset()) -> dict[int, list[tuple[str, str]]]:
    o, n = real_by_page(old), real_by_page(new)
    return {p: cs for p, cs in o.items() if p not in n and p not in skip}


def pack_missing_pages(pack: dict | None, book: dict | None, skip=frozenset()) -> dict[int, list[tuple[str, str]]]:
    pk, b = real_by_page(pack), real_by_page(book)
    return {p: cs for p, cs in pk.items() if p not in b and p not in skip}


def waived() -> str:
    return _waive.reason("zero_page_waive")


def message(book: str, pages: dict[int, list[tuple[str, str]]], what: str) -> str:
    ps = sorted(pages)
    ex = "、".join(f"{a}{c}" for a, c in pages[ps[0]][:3])
    return (f"{book}：{what} {len(ps)} 页 {ps[:12]}（例 {ex}）——整页真字不许清零。重复半叶等本不出正文的页要登记册配置 text_skip_pages；"
            f"确要清空设 --waive zero_page_waive=<理由> 再落")
