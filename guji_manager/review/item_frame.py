"""待审条目的框（CV0 12-23）：按 u 在**现行切分**的身份账里找格，再取那一格在现行产物里的框。不按格号、不猜。

只做「取框」；字段名、条目里放哪由 Web 约定后另接（本模块不写库）。

返回 `{"space": "raw_page_px@top-right", "bbox": [x0, y0, x1, y1], "cells_sha": <页状态戳或缺>, "by": "u"}`；
取不到（账没这个 u／已作废、本机没这页现行产物、产物里没这一格）→ `None`，原因记进 `miss`（调用方列清单，不带框）。
坐标原点在页图右上角（同 `raw_page_px@top-right`、人裁锚 `anchor.bbox`）。叠格 `…:14.1` 取整格的框（两半共用）。"""
from __future__ import annotations

import re
from collections.abc import Callable

SPACE = "raw_page_px@top-right"
_CELL = re.compile(r"^(?P<book>[^:]+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+)(?P<sub>[ab]{0,2})(?:\.[1-9])?$")


def _page_index(book: str, page: int):
    """(现行产物的 {(列,格,子格): (框, kind)}, 页状态戳)；本机没这页现行产物 → ({}, None)。"""
    from .._cv import ProductStore, _cell_index, _cells_versions
    from ..uid.source import page_cells_sha
    try:
        store = ProductStore()
        vs = _cells_versions(book, page, store)
        cur = vs[-1] if vs and vs[-1][0] == "current" else None
        return (_cell_index(cur[3]), page_cells_sha(book, page, store)) if cur else ({}, None)
    except Exception:                                         # noqa: BLE001 —— 本机没这页产物
        return {}, None


def frame_of_u(book: str, u: int, memo: dict | None = None, *, cell_of: Callable | None = None,
               index_of: Callable | None = None, miss: list | None = None) -> dict | None:
    """book＝册号（身份账名），u＝字格永久编号。`cell_of`／`index_of` 供测试替换。"""
    why = None
    try:
        if cell_of is None:
            from ..cell_ref import cell_of as _co
            cell_of = _co
        cell = cell_of(u, book)
    except Exception as ex:                                   # noqa: BLE001 —— UidMissing／账不存在
        cell, why = None, f"u{u} 现行账里没有（{type(ex).__name__}）"
    m = _CELL.match(str(cell)) if cell else None
    if cell and not m:
        why = f"u{u} 账里的格号不是完整格号：{cell}"
    if not m:
        if miss is not None:
            miss.append(why or f"u{u} 取不到现行格")
        return None
    memo = {} if memo is None else memo
    key = (m["book"], int(m["page"]))
    if key not in memo:
        memo[key] = (index_of or _page_index)(m["book"], int(m["page"]))
    idx, sha = memo[key]
    hit = idx.get((int(m["col"]), int(m["slot"]), m["sub"]))
    if not hit:
        if miss is not None:
            miss.append(f"u{u}（{cell}）本机没有这页现行产物或产物里没有这一格")
        return None
    return {"space": SPACE, "bbox": [round(float(x), 2) for x in hit[0]], **({"cells_sha": sha} if sha else {}), "by": "u"}
