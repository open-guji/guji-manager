# -*- coding: utf-8 -*-
"""重开旧卡时把「现行人裁字」并进候选字（GM2 12-25，SJ：史記 03 114:2:20 u26306 人裁「𬺢」，重开后候选沿用旧的、没有它，一点就盖掉人裁）。

只认用户本人的人裁（text_decision level=human、unit=cell、kind=confirm、有字），按 u 取每格最新一条。
读不到（查库出错）＝不许重开复审卡（调用方拦），宁缺勿盖。"""
from __future__ import annotations

from typing import Callable

_SQL = """SELECT u, value, ts FROM text_decision
 WHERE ws = ? AND book IN ({b}) AND level = 'human' AND unit = 'cell' AND kind = 'confirm' AND value <> '' AND u IN ({q})"""


def book_spellings(book) -> list[str]:
    """册号的几种写法（'3'／'03'／'003'）：库里 book 列各来源写法不一，u 只在一册内唯一，必须带册查。
    写法表只在 ``decisions_client.book_spellings`` 一处（12-27 统一，不要再各处自己 lstrip／zfill）。"""
    from ..decisions_client import book_spellings as _bs
    b = str(book).strip()
    if not b:
        raise ValueError("按 u 查人裁必须带册号（u 只在一册内唯一，别册同号会串）")
    return sorted(_bs(b))


def human_chars_by_u(ws: str, us: list[int], book, query: Callable | None = None) -> dict[int, str]:
    """{u: 最新人裁字}，只取这一册的。查库出错直接抛，由调用方决定拦不拦。``book`` 必给（GM2 12-25：别册同号 u 会串进来）。"""
    bs = book_spellings(book)
    if query is None:
        from ..char_track import _http_query as query
    us = sorted({int(u) for u in us if u is not None})
    best: dict[int, tuple[str, str]] = {}
    for i in range(0, len(us), 200):
        part = us[i:i + 200]
        for u, v, ts in query(_SQL.format(b=",".join("?" * len(bs)), q=",".join("?" * len(part))), [ws, *bs, *part]):
            if u is None or not v:
                continue
            if int(u) not in best or str(ts or "") >= best[int(u)][1]:
                best[int(u)] = (str(v), str(ts or ""))
    return {u: v for u, (v, _) in best.items()}


def inject_human(cards: list[dict], human: dict[int, str]) -> int:
    """卡的候选表里没有该格现行人裁字就补成第一个候选（src.human=1）；表空（只有 why）也补。返回补了几张。"""
    n = 0
    for c in cards:
        u = c.get("u")
        ch = human.get(int(u)) if u is not None else None
        if not ch:
            continue
        cands = dict(c.get("cands") or {"v": "cands/1", "by": "", "top": 0, "p_other": None})
        lst = list(cands.get("list") or [])
        if any((x or {}).get("c") == ch for x in lst):
            continue
        lst.insert(0, {"c": ch, "p": None, "fam": ch, "src": {"human": 1}})
        cands.update(list=lst, top=max(int(cands.get("top") or 0), 1))
        cands.pop("why", None)
        c["cands"] = cands
        n += 1
    return n
