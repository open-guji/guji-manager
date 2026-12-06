"""`guji pipeline seg align-gate`：2b 出口的「整页／整列对不上」闸（GM2，2026-12-05，全唐文人审规律前移①）。

背景：全唐文 031–060 册 57 个人裁格被判成 seg_page_unaligned／seg_col_unaligned，但人裁字＝库首位 57/57（库首位分都 ≥0.96）：
S01／S02 的判据（review/reasons.py）只看「参校本对不上」，不看切得好不好，这些页多半是切对了、参校对位缺。
所以闸不能一律挡：对每个命中 S01／S02 的页（列），再看**切分证据**：

- 空位格（列尾空白、框内只有版框线墨，seed_admit 记 `context_blank_cell`）算好证据；整段都是空位格的页列判「空位格·非切分」（落字问题，见 #1671 空位格填 □，不是切分）；
- 好证据（每格）：机器字＝库首位且库首位分 ≥ `--top-score`（缺省 0.96）、没有 frag／bleed／seg_kind 旗；
- 页（列）里好证据格占比 ≥ `--ok-share`（缺省 0.8）→ **对位缺·切分无恙**（对位问题：钉整理本页或标 `dzg:null`，不是切分问题，不挡）；
- 否则 → **疑切分**（挡；报告模式只列出，`--block` 才退出 3）。

纯读候选包，不改任何东西。
"""
from __future__ import annotations

import collections
from pathlib import Path

from .review import reasons as RS
from .review.pending_reason import PendingReason as PR

TOP_SCORE = 0.96
OK_SHARE = 0.8


BLANK_DOUBT = "context_blank_cell"


def is_blank_seat(c: RS.Cell) -> bool:
    """空位格：列尾空白，框内只有版框线墨（seed_admit 记 `context_blank_cell`）。不是切分问题，库首位分低、认成乱字都正常。"""
    return BLANK_DOUBT in (c.doubts or [])


def cell_ok(c: RS.Cell, top_score: float = TOP_SCORE) -> bool:
    if is_blank_seat(c):
        return True
    if c.frag or c.bleed or c.seg_kind:
        return False
    if not c.cands:
        return False
    ch, sc = c.cands[0][0], float(c.cands[0][1])
    return ch == c.char and sc >= top_score


def evaluate(cells: dict[str, RS.Cell], top_score: float = TOP_SCORE, ok_share: float = OK_SHARE) -> list[dict]:
    """→ 每个命中 S01／S02 的页（S01）或列（S02）一行：{kind, key, n, n_ok, share, verdict, cells}。"""
    lst = list(cells.values())
    ctx = RS.build_context(lst)
    groups: dict[tuple[str, str], list[RS.Cell]] = collections.defaultdict(list)
    for c in lst:
        r = RS.classify(c, ctx)
        if r is PR.SEG_PAGE_UNALIGNED:
            groups[("S01", RS._page(c.id))].append(c)
        elif r is PR.SEG_COL_UNALIGNED:
            groups[("S02", RS._col(c.id))].append(c)
    out = []
    for (kind, key), cs in sorted(groups.items()):
        ok = sum(cell_ok(c, top_score) for c in cs)
        nb = sum(is_blank_seat(c) for c in cs)
        share = ok / len(cs)
        out.append({"kind": kind, "key": key, "n": len(cs), "n_ok": ok, "n_blank": nb, "share": round(share, 3),
                    "verdict": "空位格·非切分" if nb == len(cs) else "对位缺·切分无恙" if share >= ok_share else "疑切分",
                    "cells": [c.id for c in cs]})
    return out


def run(books: list[str], root: Path, top_score: float = TOP_SCORE, ok_share: float = OK_SHARE,
        read: dict | None = None) -> list[dict]:
    """``read`` 给了就填 {册: 读到的格数}——闸一格都没读到不能算「0 命中＝过」（读错包根、册名对不上、包没取下来）。"""
    rows = []
    for b in books:
        cells = RS.book_cells(root, b)
        if read is not None:
            read[b] = len(cells)
        for r in evaluate(cells, top_score, ok_share):
            rows.append({"book": b, **r})
    return rows
