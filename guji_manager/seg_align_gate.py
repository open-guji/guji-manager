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


BAD_SHARE = 0.2          # 切分侧坏证据格占比 ≥ 此值 → 疑切分（＝旧 ok_share 0.8 的补数）


def seg_bad(c: RS.Cell) -> bool:
    """切分侧坏证据（不看读字分）：frag／bleed／seg_kind 旗，或格框过宽（并格嫌疑）。空位格不算。"""
    if is_blank_seat(c):
        return False
    return bool(c.frag or c.bleed or c.seg_kind or c.wide)


def full_col_sizes(root: Path, book: str) -> dict[str, int]:
    """全册每列的格数（含已放行格，读 seed_admit 层；`book_cells` 只给没放行的格，不能拿来数列）。"""
    out: dict[str, int] = {}
    for f in sorted(RS.decide_pages(Path(root) / book)):
        seed = RS._load_layer(f, "seed_admit")
        for col in (seed or {}).get("columns", []):
            chars = col.get("chars") or []
            if chars:
                out[RS._col(chars[0]["id"])] = len(chars)
    return out


def _mode(sizes: dict[str, int]) -> int:
    """全册最常见的列格数（版式列格数的代理）。"""
    mode = collections.Counter(sizes.values()).most_common(1)[0][0] if sizes else 0
    return mode


#: 窗边墨占比到这个数才算「可疑」（cut_gate 自己的 side_ink 旗线是 0.045，朱楓林集 2 有 17 列命中，其中 p35／p44 的几列
#: 只有 0.06–0.07、带宽正常，MBJ 看图切对；0.2 以上整册 5 列，含 p56 第 1 列 0.40）。带宽偏窄（column_narrow）不看这个数，直接算。
SIDE_INK_MIN = 0.2


def edge_cols(root: Path, book: str) -> set[str] | None:
    """cut_gate 的列旗里「带宽偏窄，或窗边墨占比 ≥ SIDE_INK_MIN」的列：``册:页:列``（CV2 12-24：band_width 不到本页中位数 75%＝column_narrow，
    两侧最低墨占比 >0.045＝side_ink；只标旗、列仍放行，所以别的闸看不到）。夹注列豁免这两个旗，查不到夹注列的窗边切笔。
    没有 cut_gate 产物返回 None（调用方当「没这项证据」，不当「没有可疑列」）。"""
    import json
    d = Path(root) / book / "cut_gate"
    fs = sorted(d.glob("p*.json")) if d.is_dir() else []
    if not fs:
        return None
    out: set[str] = set()
    for f in fs:
        try:
            gm = json.loads(f.read_text(encoding="utf-8")).get("gate_manifest") or {}
            page = int(f.stem[1:])
        except (OSError, ValueError):
            continue
        for c in gm.get("columns") or []:
            fl = [str(x) for x in (c.get("flags") or [])]
            narrow = any(x.startswith("column_narrow") for x in fl)
            ink = any(x.startswith("side_ink") for x in fl) and float(c.get("side_floor") or 0) >= SIDE_INK_MIN
            if narrow or ink:
                out.add(f"{book}:{page}:{c.get('col')}")
    return out


def evaluate(cells: dict[str, RS.Cell], top_score: float = TOP_SCORE, ok_share: float = OK_SHARE,
             legacy: bool = False, bad_share: float = BAD_SHARE, col_sizes: dict[str, int] | None = None,
             edge: set[str] | None = None) -> list[dict]:
    """→ 每个命中 S01／S02 的页（S01）或列（S02）一行：{kind, key, n, n_ok, share, verdict, cells}。

    缺省（CV4 12-24）：只看切分侧证据——① 坏证据格（frag／bleed／seg_kind／wide）占比 ≥ ``bad_share``；
    ② 命中列的格数与全册最常见列格数不符（漏切／多切）→ 疑切分；否则 → **未对位·待审**（切分无恙、读字差，
    不挡、不放行，cv 的 ref_hint 当候选）。``legacy=True`` 复现旧判据（读字分当切分好证据），仅作对照。
    """
    lst = list(cells.values())
    sizes = col_sizes or {}
    mode = _mode(sizes)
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
        nb = sum(is_blank_seat(c) for c in cs)
        if legacy:
            ok = sum(cell_ok(c, top_score) for c in cs)
            share = ok / len(cs)
            verdict = "空位格·非切分" if nb == len(cs) else "对位缺·切分无恙" if share >= ok_share else "疑切分"
        else:
            scope = [c for c in lst if (RS._page(c.id) if kind == "S01" else RS._col(c.id)) == key]   # 切分旗的格常被别的原因先认走，不在命中组里，所以按整页／整列数
            bad = sum(seg_bad(c) for c in scope)
            ok = len(scope) - bad
            share = ok / len(scope)
            cols = {RS._col(c.id) for c in cs}
            odd = {k for k in cols if mode and sizes.get(k, 0) != mode}
            n_mismatch = any(seg_bad(c) for c in lst if RS._col(c.id) in odd)   # 格数不符的那一列里要有切分旗
            if nb == len(cs):
                verdict = "空位格·非切分"
            elif bad / len(scope) >= bad_share or n_mismatch:   # 列格数不符单独不算切错（标题列、夹注列、署名列、末列都合法短），要同时有框与字不吻合的旗
                verdict = "疑切分"
            elif edge and cols & edge:                          # 12-24：命中列的窗边有墨／带宽偏窄（cut_gate 旗）→ 仍疑切分
                verdict = "疑切分"
            else:
                verdict = "未对位·待审"
        out.append({"kind": kind, "key": key, "n": len(cs), "n_ok": ok, "n_blank": nb, "share": round(share, 3),
                    "verdict": verdict, "cells": [c.id for c in cs]})
    return out


def run(books: list[str], root: Path, top_score: float = TOP_SCORE, ok_share: float = OK_SHARE,
        read: dict | None = None, legacy: bool = False) -> list[dict]:
    """``read`` 给了就填 {册: 读到的格数}——闸一格都没读到不能算「0 命中＝过」（读错包根、册名对不上、包没取下来）。"""
    rows = []
    for b in books:
        cells = RS.book_cells(root, b)
        if read is not None:
            read[b] = len(cells)
        sizes = None if legacy else full_col_sizes(root, b)
        edge = None if legacy else edge_cols(root, b)
        for r in evaluate(cells, top_score, ok_share, legacy=legacy, col_sizes=sizes, edge=edge):
            rows.append({"book": b, **r})
    return rows
