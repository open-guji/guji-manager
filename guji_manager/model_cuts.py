"""模型切线 → 整列格表：整页坐标换成列图坐标，夹注 a、b 配对（CV2，2026-12-22）。

两处用同一段代码：

- **过渡期的钉**：`guji seg model-cuts <切线.jsonl> --only 册:页:列 … --write` 把看过图、确认现行切错而模型切对的列写成
  manual-cells。来源记在 `label_origin: model` 和 `input.cut_source`，新架构上线后按它认出来撤掉（`--list`）。
- **裁决层**：同一份格表就是 `row_segment.alt_cuts` 表里带 `cells` 的行（`--alt-table` 出；行里 `src: model:<版本>`，cv 凭它认出是模型切的、按「和整理本相合」挑列）。

切线表一行一列：`{"id": "001:26:11", "cells": [["char", 686.3, 875.8], ["a", …], ["b", …]]}`，y 是原图 y；种类 char 整字、a 夹注右行、
b 夹注左行。横线按文字带中线（夹注按各自半行的中线）换到列图，列歪、三段折线、逐行插值都照 `ColumnMapper`。

**单行小注**：一段夹注从头到尾只有右行（左边没有字）时，写成 cv 的 `jiazhu_solo`——占整格号、`sub` 空、不分左右，和现行切字的写法一致
（全上古文「光武時」、单个「闕」）。段里只要有一格左行，就仍按双行小注走，末行缺左格的照旧只出 a。

**配不上就不转**，写明原因：一段夹注里 a 与 b 的格数差不是 0 或 1；同号的 a、b 上下错开（重叠不到矮格的四成）；格框倒序、
出了列图。这里不猜、不补格。
"""
from __future__ import annotations

from collections import Counter

KINDS = {"char": "char", "a": "jiazhu_a", "b": "jiazhu_b"}
#: 同号 a、b 的上下重叠至少占矮的那格这么多，否则当配错
PAIR_OVERLAP = 0.4
#: 切线允许出列图上下边这么多个本列中位格高（模型给端格补的白边），超出的部分截掉；格心也在外面就不转
OUT_CLIP = 0.5


class CutsError(ValueError):
    """这一列的切线转不成格表；文字就是原因。"""


def page_y_to_col(mapper, y: float, x: float) -> float:
    """原图 y → 列图 y，在列图横坐标 x 处量（列图 y 越大原图 y 越大，二分）。"""
    lo, hi = -float(mapper.out_h) * 0.1, float(mapper.out_h) * 1.1
    for _ in range(48):
        mid = (lo + hi) / 2
        if mapper.to_page_tl(float(x), mid)[1] < y:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def segments(cuts: list) -> list[list]:
    """自上而下分段：一个整字自成一段，连着的夹注格成一段。"""
    out: list[list] = []
    for c in sorted(cuts, key=lambda c: (c[1] + c[2])):
        if c[0] not in KINDS:
            raise CutsError(f"不认识的种类 {c[0]!r}")
        if c[0] != "char" and out and out[-1][0][0] != "char":
            out[-1].append(c)
        else:
            out.append([c])
    return out


def _pair(seg: list, first: int) -> None:
    a, b = ([c for c in seg if c[0] == k] for k in ("a", "b"))
    where = f"第 {first} 格起的夹注"
    if len(a) - len(b) not in (0, 1):
        raise CutsError(f"{where}右行 {len(a)} 格、左行 {len(b)} 格，配不上")
    for i, (p, q) in enumerate(zip(a, b)):
        ov = min(p[2], q[2]) - max(p[1], q[1])
        if ov < PAIR_OVERLAP * min(p[2] - p[1], q[2] - q[1]):
            raise CutsError(f"{where}第 {i + 1} 行左右两格上下错开")


def to_cells(cuts: list, mapper, content_x: tuple[float, float], gap_x: float | None = None) -> list[dict]:
    """一列切线（原图 y）→ manual-cells 格表（列图坐标，格号从 1 起，夹注同号一对，段内先 a 后 b）。转不了抛 `CutsError`。

    `gap_x`：夹注两行之间的缝（列图 x）；不给取文字带正中。"""
    if not cuts:
        raise CutsError("没有切线")
    x0, x1 = float(content_x[0]), float(content_x[1])
    gap = (x0 + x1) / 2 if gap_x is None else float(gap_x)
    span = {"char": (x0, x1), "a": (gap, x1), "b": (x0, gap)}
    hs = sorted(c[2] - c[1] for c in cuts)
    slack, h_col = OUT_CLIP * hs[len(hs) // 2], float(mapper.out_h)
    out, slot = [], 1
    for seg in segments(cuts):
        solo = all(c[0] == "a" for c in seg)
        if seg[0][0] != "char" and not solo:
            _pair(seg, slot)
        n = 0
        for k in ("char", "a", "b"):
            rows = [c for c in seg if c[0] == k]
            n = max(n, len(rows))
            sx = span[k]
            for i, (_, ya, yb) in enumerate(rows):
                xm = (sx[0] + sx[1]) / 2
                t, d = page_y_to_col(mapper, ya, xm), page_y_to_col(mapper, yb, xm)
                if t < -slack or d > h_col + slack or not 0 <= (t + d) / 2 <= h_col:
                    raise CutsError(f"第 {slot + i} 格落在列图外（{t:.0f}–{d:.0f}，列图高 {h_col:.0f}）")
                out.append({"slot": slot + i, "sub": None if k == "char" or solo else k,
                            "kind": "jiazhu_solo" if solo else KINDS[k],
                            "x0": round(sx[0], 1), "x1": round(sx[1], 1),
                            "y0": round(max(0.0, t), 1), "y1": round(min(h_col, d), 1)})
        slot += n
    for k in (None, "a", "b"):
        col = [c for c in out if c["sub"] == k]
        for p, q in zip(col, col[1:]):
            if q["y0"] < p["y1"] - 2 or q["y1"] <= q["y0"]:
                raise CutsError(f"第 {p['slot']} 格与第 {q['slot']} 格上下叠住")
    return out


def counts(cells: list[dict]) -> str:
    n = Counter(c.get("sub") or "" for c in cells if c.get("kind") != "blank")
    return f"{n['']}/{n['a']}/{n['b']}"


def gap_of(column) -> float | None:
    """现行产物这一列量到的夹注缝（各夹注格 `gap_center` 的中位）；没有夹注格返回 None。"""
    g = sorted(float(c.gap_center) for c in column.cells
               if getattr(c, "gap_center", None) is not None and str(c.kind) in ("jiazhu_a", "jiazhu_b"))
    return g[len(g) // 2] if g else None


def is_model_pin(item: dict) -> bool:
    return item.get("status") == "active" and bool((item.get("input") or {}).get("cut_source"))
