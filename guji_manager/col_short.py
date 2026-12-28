# -*- coding: utf-8 -*-
"""列内大量缺格自检（GM2，12-28 总管令；先只警告）：一列里只切出很少的格，格外的位置上图上还有字墨，书文该列也短。

与 col_miss（整列没窗）互补：这里列窗有格、只是格数远少于一列该有的（13:90 第 8 列 5 格／应约 21 格；14:34 左缘列）。
现成的 ``ops/col_gate`` 「dropped」（GUJI-661）按格的横向范围找墨，格整体错位的列（13:90）找不到，所以这里按列窗找。三样合起来才报：
  ① 本列格数 < 页内其他列格数中位数 × short_frac（缺省 0.5；夹注列按同一尺子比，不另算）；
  ② 本列列窗内、格以外的位置上有墨的「一格高」段数 ≥ max(min_lost, 本列已有格数 × 0.5)（段末短列、抬头空白处没墨，不报）；
  ③ 书文该列有字格数 ≤ 本列格数＋1（书文里补过就不报）；书文读不到＝None，不排除。
不适用：本列格数 <9（题名列）；页内其他列格数中位数 <18（卷题页、官衔页、稀疏页，含未在册配置声明的；格数只数非 blank 格）；调用方先排掉册配置声明的非正文页（卷题、官衔页、表格页、目录等）；页内有格列 <4；本列 0 格（归 col_miss／有墨 0 格列）。
"""
from __future__ import annotations

DEFAULTS = {"short_frac": 0.5, "min_lost": 3, "min_cols": 4, "ink_frac": 0.06, "min_ref": 18, "min_cells": 9}


def candidate_cols(rs_doc: dict, thr: dict | None = None) -> list[tuple[int, int, float]]:
    """只看包（不读图）：返回格数不正常的列 [(列号, 格数, 页内中位数)]；没有就不必读图。"""
    t = {**DEFAULTS, **(thr or {})}
    cols = (rs_doc.get("cells") or rs_doc).get("columns") or []
    n = {c["col"]: sum(1 for x in c.get("cells") or [] if x.get("kind") != "blank") for c in cols if "col" in c}
    full = sorted(v for v in n.values() if v > 0)
    if len(full) < t["min_cols"]:
        return []
    out = []
    for k, v in n.items():
        rest = sorted(x for kk, x in n.items() if kk != k and x > 0)
        med = rest[len(rest) // 2]
        if med < t["min_ref"]:                  # 其他列也短＝卷题页、官衔页、稀疏页（短列是本来的样子），不报
            continue
        if t["min_cells"] <= v < med * t["short_frac"]:      # 格数 <9 的短列几乎都是卷首叶／传首页的题名列（晋书 20:3、26:7，后汉书 08:3 回放全是），不报
            out.append((k, v, float(med)))
    return out


def check_page(rs_doc: dict, bd_doc: dict | None, gray, thr: dict | None = None, bt_col_cells: dict | None = None) -> list[dict]:
    """→ [{"列", "格", "应有", "缺墨段"}]。gray：原图灰度 ndarray（H×W）；bt_col_cells：{列号: 书文该列有字格数}（读不到传 None）。
    缺墨段＝本列**列窗**内（border_detect 列线，不用格的横向范围）、格的 y 区间之外、按一格高（row_segment period）切开后墨占比 ≥ ink_frac 的段数。
    不直接用 ops/col_gate 的 dropped：它按格的横向范围找墨，13:90 这类格整体错位、只盖住列窗一角的列找不到（已试）。"""
    import numpy as np
    t = {**DEFAULTS, **(thr or {})}
    cands = candidate_cols(rs_doc, t)
    if not cands or gray is None or not bd_doc:
        return []
    cols = {c["col"]: c for c in (rs_doc.get("cells") or rs_doc).get("columns") or [] if "col" in c}
    period = float((rs_doc.get("cells") or rs_doc).get("period") or 0)
    lines = {l["col"]: l for l in (bd_doc.get("line_index") or bd_doc).get("lines") or [] if "col" in l}
    H, W = gray.shape
    ys = [y for c in cols.values() for k in c.get("cells") or [] for _, y in k["quad_page"]]
    if not ys or period <= 0:
        return []
    ya, yb = int(min(ys)), int(max(ys))
    out = []
    for col, n, med in cands:
        l = lines.get(col)
        if not l:
            continue
        w = l["x1"] - l["x0"]
        a, b = int(W - l["x1"] + 0.12 * w), int(W - l["x0"] - 0.12 * w)
        a, b = max(0, a), min(W, b)
        if b - a < 20:
            continue
        if col in (min(lines), max(lines)):       # 最外侧列里有魚尾黑块＝版心（整列排除后只剩零星格，书线另有排除名单管），不报
            from .col_miss import _runs
            if _runs(((gray[ya:yb, int(W - l["x1"]):int(W - l["x0"]) + 1] < 128).mean(axis=1)) > 0.5) >= 0.006 * (yb - ya):
                continue
        cov = np.zeros(H, bool)
        for k in cols[col]["cells"]:
            q = [y for _, y in k["quad_page"]]
            cov[max(0, int(min(q))):min(H, int(max(q)) + 1)] = True
        ink = (gray[:, a:b] < 128).mean(axis=1)
        lost, y = 0, ya
        while y + period * 0.6 <= yb:
            y1 = min(yb, int(y + period))
            seg = slice(int(y), y1)
            if cov[seg].mean() < 0.3 and ink[seg].mean() >= t["ink_frac"]:
                lost += 1
            y = y1
        if lost < max(t["min_lost"], 0.5 * n):
            continue
        if bt_col_cells is not None and bt_col_cells.get(col, 0) > n + 1:
            continue
        out.append({"列": col, "格": n, "应有": round(med), "缺墨段": lost})
    return out


def book_text_col_cells(book_id: str, vol: str, page: int, root=None) -> dict | None:
    """书文该页每列有字格数 {列号: n}；读不到 None（根目录同 col_miss.book_text_cols）。"""
    import json
    import os
    from pathlib import Path
    r = Path(root or os.environ.get("GUJI_BOOK_TEXT", ""))
    if not str(r) or str(r) == ".":
        return None
    f = r / book_id[-3] / book_id[-2] / book_id[-1] / book_id / "default" / f"{vol}.char.json"
    try:
        pages = json.loads(f.read_text(encoding="utf-8"))["pages"]
    except (OSError, ValueError, KeyError):
        return None
    for p in pages:
        if int(p.get("page", -1)) == int(page):
            return {int(c["col"]): len(c.get("cells") or []) for c in p.get("columns", []) if "col" in c}
    return None
