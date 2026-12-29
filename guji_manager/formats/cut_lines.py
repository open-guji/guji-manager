"""切分格的上下切缝（折线）→ 页坐标折线，导出进 pages.json 字框 `cut`、cord v0.5 `cells[].cut`。

cv 切行（row_segment）给有些格的上沿／下沿用了折线缝 `seam_top`／`seam_bottom`（列图坐标，每 x 一个 y，
下标从格左界 `int(round(x0))` 起，见 cv `products/kinds/cells.py`、`seg/seam.py`），矩形 `y0`／`y1` 仍是直线。
以前导出只写 cell_shrink 的墨框，折线丢了，网站审阅卡从没画过（2026-12-29 Sheldon 要求显示并可调整，
设计稿 kaiyuanguji-web `docs/审阅卡切分调整-设计.md`）。

格式：`{"t": [[x, y], …], "b": [[x, y], …]}`——左上原点页坐标（与字框 `box` 同一套），各自从左到右、x 严格递增，
每条 2–24 点（Douglas–Peucker 简化，容差 1px 起，点多就放宽），保留 1 位小数。只有上或下至少一边是折线的格才写；
直的那边写两端点。列图 → 页坐标走 cv `ColumnMapper`（与 `quad_page` 同一套逆映射），再按 `x_tl = (W-1) - x_tr` 换左上原点。
"""
from __future__ import annotations

import math

MAX_PTS = 24
EPS0 = 1.0


def _seg_dist(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    if L == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def rdp(pts: list, eps: float) -> list:
    """Douglas–Peucker（迭代，不递归）：保留两端点。"""
    n = len(pts)
    if n <= 2:
        return list(pts)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        best, k = -1.0, -1
        for m in range(i + 1, j):
            d = _seg_dist(pts[m], pts[i], pts[j])
            if d > best:
                best, k = d, m
        if best > eps:
            keep[k] = True
            stack.append((i, k))
            stack.append((k, j))
    return [p for p, f in zip(pts, keep) if f]


def simplify(pts: list, max_pts: int = MAX_PTS, eps: float = EPS0) -> list:
    """简化到 ≤ max_pts 点：容差从 eps 起，不够就 ×1.5 放宽。"""
    out = rdp(pts, eps)
    while len(out) > max_pts:
        eps *= 1.5
        out = rdp(pts, eps)
    return out


def _tidy(pts: list) -> list | None:
    """按 x 排、相邻 x 差 < 1 的去掉（保留两端）、取 1 位小数；不足两点返回 None。"""
    pts = sorted(pts, key=lambda p: p[0])
    out: list = []
    for p in pts:
        if out and p[0] - out[-1][0] < 1.0:
            if p is pts[-1] and len(out) > 1:      # 末点必留：顶掉前一个
                out[-1] = p
            continue
        out.append(p)
    out = [[round(float(x), 1), round(float(y), 1)] for x, y in out]
    for a, b in zip(out, out[1:]):                 # 取整后仍要严格递增
        if not b[0] > a[0]:
            return None
    return out if len(out) >= 2 else None


def _edge(seam, x0: float, x1: float, y: float, to_tl) -> list | None:
    """一条边（列图）→ 页坐标点列（未简化）。没有折线就是 (x0,y)–(x1,y) 两端点。"""
    if not seam:
        return [to_tl(x0, y), to_tl(x1, y)]
    xs0 = int(round(x0))
    pts = [to_tl(float(xs0 + i), float(v)) for i, v in enumerate(seam) if x0 - 0.5 <= xs0 + i <= x1 + 0.5]
    return pts if len(pts) >= 2 else [to_tl(x0, y), to_tl(x1, y)]


def cell_cut(cell, mapper, width: int, max_pts: int = MAX_PTS) -> dict | None:
    """一格（cv `CellRec`）→ `{"t", "b"}`；上下都没有折线、或映射不出返回 None。"""
    st, sb = getattr(cell, "seam_top", None), getattr(cell, "seam_bottom", None)
    if not st and not sb:
        return None
    if mapper is None:
        return None
    W = int(width)

    def to_tl(x: float, y: float):
        X, Y = mapper.to_page_tr(x, y)
        return ((W - 1) - float(X), float(Y))

    x0, x1 = float(cell.x0), float(cell.x1)
    if not x1 > x0:
        return None
    try:
        t = _edge(st, x0, x1, float(cell.y0), to_tl)
        b = _edge(sb, x0, x1, float(cell.y1), to_tl)
    except Exception:  # noqa: BLE001 —— 映射异常（列窗坏）就不出折线，不拦导出
        return None
    t = _tidy(simplify(sorted(t), max_pts))
    b = _tidy(simplify(sorted(b), max_pts))
    if t is None or b is None:
        return None
    return {"t": t, "b": b}


def page_mappers(store, book: str, key: str) -> tuple[dict, int | None]:
    """一页各列的 `ColumnMapper`（{列号: mapper}）与页宽；列窗取 `column_warp`，没有退 `column_crop`。读不到返回 ({}, None)。"""
    from .._cv import ColumnMapper
    for step in ("column_warp", "column_crop"):
        try:
            wins = store.read(book, step, key, "column_windows")
        except Exception:  # noqa: BLE001
            wins = None
        if wins is None or not getattr(wins, "columns", None):
            continue
        out = {}
        for w in wins.columns:
            try:
                out[w.col] = ColumnMapper.of(wins.page_size[0], w)
            except Exception:  # noqa: BLE001
                continue
        return out, int(wins.page_size[0])
    return {}, None
