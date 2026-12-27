"""模型切线 → 整列格表：整页坐标换成列图坐标，夹注 a、b 配对（CV2，2026-12-22）。

两处用同一段代码：

- **过渡期的钉**：`guji seg model-cuts <切线.jsonl> --only 册:页:列 … --write` 把看过图、确认现行切错而模型切对的列写成
  manual-cells。来源记在 `label_origin: model` 和 `input.cut_source`，新架构上线后按它认出来撤掉（`--list`）。
- **裁决层**：同一份格表就是 `row_segment.alt_cuts` 表里带 `cells` 的行（`--alt-table` 出；行里 `src: model:<版本>`，cv 凭它认出是模型切的、按「和整理本相合」挑列）。

切线表一行一列：`{"id": "001:26:11", "cells": [["char", 686.3, 875.8], ["a", …], ["b", …]]}`，y 是原图 y；种类 char 整字、a 夹注右行、
b 夹注左行。横线按文字带中线（夹注按各自半行的中线）换到列图，列歪、三段折线、逐行插值都照 `ColumnMapper`。

**单行小注**：一段夹注从头到尾只有右行（左边没有字）时，写法跟现行产物同一位置的格走，人裁和字格号才挂得住：现行是
`jiazhu_solo` 或整字（格号不带 a），就写 `jiazhu_solo`——占整格号、`sub` 空；现行是右半格（格号带 a），就仍写右半格 a。
两种写法 cv 自己都在用（后汉书 05 册右半格 245 格、单行小注 38 格），所以不能一律写成一种。

**配不上就不转**，写明原因：一段夹注里 a 与 b 的格数差不是 0 或 1；同号的 a、b 上下错开（重叠不到矮格的四成）；格框倒序、
出了列图。这里不猜、不补格。
"""
from __future__ import annotations

import re
from collections import Counter

KINDS = {"char": "char", "a": "jiazhu_a", "b": "jiazhu_b"}
#: 同号 a、b 的上下重叠至少占矮的那格这么多，否则当配错
PAIR_OVERLAP = 0.4
#: 切线允许出列图上下边这么多个本列中位格高（模型给端格补的白边），超出的部分截掉；格心也在外面就不转
OUT_CLIP = 0.5

#: 某版模型看图确认切错、不许拿来出格表的页：(模型, 书 id, 册) → (起页, 止页, 改用什么、为什么)。
#: 新版模型在这些页的考题上过了才删；别的页切得不好，单列看图、用 --only 挑，不往这里加（整部书系统性切错的例外，按册全页写）。
NOT_FOR = {
    ("g5", "988g25ri0x", "05"): (213, 225, "后汉书曆志：第五版把挤紧的「十四」并成一格、丢一对字夹注「分八」；用第四版（--model g4）的切线。矮格罚分改 4 后 12-25 重验仍错 10 处，第四版错 4 处"),
    **{("g5", "99k3i35yww", f"{v:02d}"): (1, 9999, "脉经整部：第五版常把「一」和邻字并成一格，现行框本来分得对（6 册 72 列误报，12-25 看图；矮格罚分改 4 后仍有 54 列，多是夹注「一作」）；补训前不拿它的切线作备选，第四版也不更好")
       for v in range(1, 7)},
}

#: 各版 ColNet 能力档案（来自 2026-12-26 七套考题全量对比，见 ai-team `g6与g6b完整实验报告与R2归档-2026-12-26.md`）。
#: 仅作声明与选型参考；禁用门禁仍以 `NOT_FOR` / `check_model_page()` 为准。默认仍保持 `g5`，待盲比与复验通过后再切。
MODEL_CAPABILITIES = {
    "g4": {
        "default": False,
        "recommended_for": ("后汉书曆志对照备用", "挤紧并格历史对照"),
        "strengths": ("后汉书曆志 25/30（优于 g5 18/30）",),
        "caveats": ("难例 837/895、近空白 225/243（漏 3）弱于 g5/g6/g6b",),
        "metrics": {
            "regular_count": 3029,
            "regular_exact": 2337,
            "hard": 837,
            "hard_supp": 25,
            "near_blank": 225,
            "key_cols": 27,
            "merge_yi_seal": 200,
            "tail_yi": 49,
        },
    },
    "g5": {
        "default": True,
        "recommended_for": ("现行默认（除 NOT_FOR 限定页）", "「一」零漏基线对照"),
        "strengths": ("近空白漏 0", "列尾一 50/51（漏尾一 0）", "常规整列全对 2337"),
        "caveats": ("难例补 18/30、并一印章 167/378（多报 265）；受 NOT_FOR 限制于后汉书 05 p213–225 与脉经全 6 册",),
        "metrics": {
            "regular_count": 3040,
            "regular_exact": 2337,
            "hard": 868,
            "hard_supp": 18,
            "near_blank": 238,
            "key_cols": 28,
            "merge_yi_seal": 167,
            "tail_yi": 50,
        },
    },
    "g6": {
        "default": False,
        "recommended_for": ("常规通用候选", "难例与重点列", "待盲比后汉书曆志"),
        "strengths": ("常规字数对 3052、整列全对 2342", "难例 872/895", "难例补 27/30", "重点列 29/34（漏 1）", "并一印章 279/378"),
        "caveats": ("漏一 9（vs g5 5）、漏尾一 2（vs g5 0）；暂未改默认，待盲比与复验",),
        "metrics": {
            "regular_count": 3052,
            "regular_exact": 2342,
            "hard": 872,
            "hard_supp": 27,
            "near_blank": 239,
            "key_cols": 29,
            "merge_yi_seal": 279,
            "tail_yi": 50,
        },
    },
    "g6b": {
        "default": False,
        "recommended_for": ("印章底纹/框线残墨多", "挤紧并格与后汉书曆志", "脉经复核", "与 g6 双模互补复审"),
        "strengths": ("难例补 29/30（坏 0）", "并一印章 290/378（并尾一 0）", "含 14 列零泄漏 real_mj，脉经漏一较 g6 减半"),
        "caveats": ("p7=.06 影响框边定位，常规整列全对 2312（低于 2328 门槛），不宜单独取代默认",),
        "metrics": {
            "regular_count": 3044,
            "regular_exact": 2312,
            "hard": 871,
            "hard_supp": 29,
            "near_blank": 239,
            "key_cols": 26,
            "merge_yi_seal": 290,
            "tail_yi": 50,
        },
    },
}

#: 单行小注与上下整字的框叠住不超过矮格这么多，就在叠住处正中分开（模型对两种格各自定上下边，实测都在 0.17 以内）；再多就不转
SOLO_OVERLAP = 0.25


class CutsError(ValueError):
    """这一列的切线转不成格表；文字就是原因。"""


def check_model_page(model: str, ws: str, vol: str, page: int) -> None:
    """这版模型在这一页不许用就抛 `CutsError`。`model` 写成 g5、g5.pt、colnet-g5 都认。"""
    for (m, w, v), (p0, p1, why) in NOT_FOR.items():
        if w == ws and v == str(vol).zfill(2) and p0 <= int(page) <= p1 and re.search(rf"(?<![a-z0-9]){m}(?![0-9])", model.lower()):
            raise CutsError(f"第 {p0}–{p1} 页不用模型 {m}：{why}")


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


def _was_right_half(cur: list[dict] | None, y0: float, y1: float) -> bool:
    """现行产物在这个位置（列图 y，重叠过半）的格是不是夹注右半格（`sub` 为 a）。"""
    best, sub = 0.5 * (y1 - y0), None
    for c in cur or ():
        ov = min(y1, c["y1"]) - max(y0, c["y0"])
        if c.get("sub") != "b" and ov > best:
            best, sub = ov, c.get("sub")
    return sub == "a"


def to_cells(cuts: list, mapper, content_x: tuple[float, float], gap_x: float | None = None,
             cur: list[dict] | None = None) -> list[dict]:
    """一列切线（原图 y）→ manual-cells 格表（列图坐标，格号从 1 起，夹注同号一对，段内先 a 后 b）。转不了抛 `CutsError`。

    `gap_x`：夹注两行之间的缝（列图 x）；不给取文字带正中。
    `cur`：现行产物这一列的格（列图坐标）。单行小注的写法跟它走，见模块头；不给一律写 `jiazhu_solo`。"""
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
                alone = solo and not _was_right_half(cur, t, d)
                out.append({"slot": slot + i, "sub": None if k == "char" or alone else k,
                            "kind": "jiazhu_solo" if alone else KINDS[k],
                            "x0": round(sx[0], 1), "x1": round(sx[1], 1),
                            "y0": round(max(0.0, t), 1), "y1": round(min(h_col, d), 1)})
        slot += n
    for k in (None, "a", "b"):
        col = [c for c in out if c["sub"] == k]
        for p, q in zip(col, col[1:]):
            over = p["y1"] - q["y0"]
            if ("jiazhu_solo" in (p["kind"], q["kind"]) and p["kind"] != q["kind"]
                    and 0 < over <= SOLO_OVERLAP * min(p["y1"] - p["y0"], q["y1"] - q["y0"])):
                p["y1"] = q["y0"] = round((p["y1"] + q["y0"]) / 2, 1)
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
