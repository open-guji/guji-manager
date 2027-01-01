"""首跑出口自检（P0-G，WYG 复盘线任务书 12-20，用户「P0、P1 都要开，所有的修复都要永久性生效」）。

`guji pipeline seg audit <册…>`：一册书首跑出包后、`promote --main` 前，把此前散在三书书仓里的切分扫描器统一跑一遍，
出分档报告＋叠框图。**不硬拦**：有 P0 命中报「不建议标 main」，退出码仍 0（`--strict` 才退出 3）。

扫描器（几何判据，不判字；叠框一律 W−x）：
  tail_overrun  列首/列尾格被截字：**按最终字框（cell_shrink）量**，框外、与框内笔画连着的墨伸出 ≥0.18×框高报 P1、≥0.4× P0。
                12-31 在总目／汉书上校验：原来量 row_segment 行框，而送去认字的是收缩后的字块（常比行框长），总目 4,197 条 P1
                里绝大多数字是全的。某页没有 cell_shrink 才退回行框量法（覆盖行里写明）。
  unboxed       有字没框：列内有整字大小的墨，却没有任何最终字框盖住（漏切的抬头字、串行页、被劈开只框了半个）。P0。
                版框条、麻点（钤印／污损）不报；藏书章大字仍会误报，须看图。
  straddle      整页错半列：界栏（版面纵向带里贯穿的竖线）落在大字格框内部。同页 ≥3 列才报，P0。
                （12-31 汉书：现行 ★main 6 页整页错半列、目录页 01:55／01:61，出口闸和别的检测器都没拦住。）
  all_cut       正文列「字被切两格／两字并一格」：疑切开、疑并格（列尾拉长不报）。P1。
  wide_col      某列宽 >1.6×本页中位列宽（两物理列并成一列，border_detect 漏竖线）。P0。
  seam          整页通栏细横线（拼缝双横线）离上/下粗框 >40px、横穿首/末行字。P1（建议 hint：seam_band_erase）。
  t3            T3 夹注/大字交界 R1：大字格里其实是并排两个小字（紧邻夹注段）。P1。
  premain       `seg premain` 的绝对检查。INK_BLANK（判空有墨）／FEWER（格数少于整理本）记 P0；TALL／SHORT／SLIVER／PAIR 记 P1
                （12-31 抽看：过高多是单个大字、过矮的最终字块是全的、过小在汉书上多是圆圈号）。`seg premain` 作硬闸时不变。
  cellq         cut-gate 字框质量分（cv scripts/cellq_scan.py，cellq_v1）：最大分 ≥0.99 P0、≥0.8 P1；另记 ≥0.5／≥0.8／≥0.95 格数与占比。

**零命中和没扫分开写**：每册每扫描器记 ran（读了几页/共几页）或 skipped（缺原图、缺 torch／权重、没 cv 脚本…），报告里「零命中」与「没扫」是两种写法；
一页都没读到的册不算通过（退出码 2）。阶段 A 报告模板要这份覆盖行（「全册已跑」）。

P-SEG／P-MISS 占比（待审里切分类的占比）在 `guji pending-stats --cq-dir` 里算；本命令给 `--cells-tsv`（pending-stats 的 cells.tsv）也会带上。
"""
from __future__ import annotations

import csv
import json
import os
import statistics
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

P0, P1, P2 = "P0", "P1", "P2"
SCANNERS = ("tail_overrun", "unboxed", "straddle", "all_cut", "wide_col", "seam", "t3", "premain", "cellq")
IMAGE_SCANNERS = ("tail_overrun", "unboxed", "straddle", "all_cut", "seam", "t3")      # 要原图；wide_col／premain 只读产物
TAIL_FLAG, TAIL_FIX = 0.18, 0.4        # e／格高：打旗、要修
SPECK_DEMOTE = 0.6                     # 框外斑点密度（面积<25px 的墨点个数／千像素）≥此值：钤印／污渍斑页，P0 只降 P1，不删（GM1 12-24）
WIDE_RATIO = 1.6
STRADDLE_FILL, STRADDLE_MIN_COLS, STRADDLE_MARGIN = 0.85, 3, 0.12       # 界栏占版面高、同页几列、框左右各让出多少
PREMAIN_P0 = ("INK_BLANK", "FEWER")     # 其余 premain 类别在 audit 里记 P1
CQ_P0, CQ_P1 = 0.99, 0.8
SKIP_PAGES_LE = {"tail_overrun": 6, "all_cut": 3}   # 封面、序跋页不扫（同书仓脚本）


@dataclass
class Hit:
    vol: str
    page: int
    col: int
    slot: str
    scanner: str
    tier: str
    score: float
    note: str


# ---------------------------------------------------------------- 基础

def otsu_ink(gray):
    """灰度图 → 墨（True）布尔图，Otsu 阈值。"""
    import numpy as np
    g = np.asarray(gray, dtype=np.uint8)
    h = np.bincount(g.ravel(), minlength=256).astype(float)
    tot = h.sum()
    sa = (np.arange(256) * h).sum()
    sb = wb = 0.0
    best = (0.0, 128)
    for t in range(256):
        wb += h[t]
        if wb == 0:
            continue
        wf = tot - wb
        if wf == 0:
            break
        sb += t * h[t]
        v = wb * wf * (sb / wb - (sa - sb) / wf) ** 2
        if v > best[0]:
            best = (v, t)
    return g <= best[1]


def cell_box(c: dict, W: int) -> tuple[float, float, float, float]:
    q = c["quad_page"]
    xs = [W - a for a, _ in q]
    ys = [b for _, b in q]
    return min(xs), min(ys), max(xs), max(ys)


def _slot(c: dict) -> str:
    return f"{c.get('slot')}{c.get('sub') or ''}"


# ---------------------------------------------------------------- 逐页扫描器

def speck_density(ink, x0: int, x1: int, ya: int, yb: int) -> float | None:
    """框外带（ya..yb 行、x0..x1 列）里小斑点（8 连通、面积<25px）的个数／千像素；印章噪点、污渍斑 ≥0.98，
    真截字（框外是大字形笔画）≤0.23。校准（本函数口径，原图框外带）：假 0.98–2.86（三国志 06:139×2、12:141×2、13:99，后汉书 30:151，汉书 01:38 共 7 条）、真 0–0.23（8 条）；阈值取 0.6。
    cv2 不可用或带太小返回 None（不降级）。"""
    ya, yb = max(0, ya), min(ink.shape[0], yb)
    if yb - ya < 40 or x1 - x0 < 20:
        return None
    try:
        import cv2
    except ImportError:
        return None
    m = ink[ya:yb, max(0, x0):x1].astype("uint8")
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    small = int((st[1:, cv2.CC_STAT_AREA] < 25).sum())
    return small / (m.shape[0] * m.shape[1] / 1000)


def scan_tail_overrun(vol: str, page: int, cols: list[dict], ink, W: int) -> list[Hit]:
    """列首/列尾格被截字（同 tail_overrun_scan.py）：对每列最首、最末格看框外紧邻连续墨。"""
    H = ink.shape[0]
    hits: list[Hit] = []
    for c in cols:
        cs = [x for x in c["cells"] if x.get("kind") in ("char", "jiazhu_a", "jiazhu_b")]
        if len(cs) < 8:
            continue
        bx = [(cell_box(x, W), x) for x in cs]
        for tag, (b, x) in (("首", min(bx, key=lambda t: t[0][1])), ("末", max(bx, key=lambda t: t[0][3]))):
            x0, y0, x1, y1 = [int(round(t)) for t in b]
            h, w = y1 - y0, x1 - x0
            if h < 20 or w < 20:
                continue
            xa, xb = x0 + int(0.15 * w), x1 - int(0.15 * w)
            e = gap = 0
            y = y1 if tag == "末" else y0 - 1
            step = 1 if tag == "末" else -1
            lim = int(0.8 * h) + 6
            for k in range(lim):
                yy = y + step * k
                if yy < 0 or yy >= H:
                    break
                r = float(ink[yy, xa:xb].mean())
                if r >= 0.6:           # 版框带：停
                    break
                if r > 0.01:
                    e, gap = k + 1, 0
                else:
                    gap += 1
                    if gap > 5:
                        break
            if TAIL_FLAG * h <= e <= 0.8 * h and e < lim - 6:
                tier = P0 if e >= TAIL_FIX * h else P1
                note = f"{tag}格框外连续墨 {e}px＝{e / h:.2f}×格高 {h}（≥{TAIL_FIX}要修、≥{TAIL_FLAG}打旗）"
                if tier == P0:
                    band = (y1, y1 + int(1.5 * h)) if tag == "末" else (y0 - int(1.5 * h), y0)
                    sd = speck_density(ink, x0, x1, *band)
                    if sd is not None and sd >= SPECK_DEMOTE:
                        tier = P1
                        note += f"；框外斑点密度 {sd:.2f}≥{SPECK_DEMOTE}（疑钤印／污渍斑页）P0 降 P1，仍须看图"
                hits.append(Hit(vol, page, c["col"], _slot(x), "tail_overrun", tier, round(e / h, 2), note))
    return hits


def final_boxes(path: Path, W: int) -> list[dict] | None:
    """cell_shrink 页 → [{"col", "cells": [{"slot","sub","empty","box":(x0,y0,x1,y1)}]}]（x 已翻回原图坐标）。没有这页返回 None。"""
    if not path.is_file():
        return None
    from .alt_cut import cell_shrink_columns       # 备选切法列读 alt_columns 那份，不直接读 columns
    cols = cell_shrink_columns(json.loads(path.read_text(encoding="utf-8")), path.parent.parent, int(path.stem[1:]))
    out = []
    for c in cols:
        cells = []
        for y in c.get("chars", []):
            b = y.get("bbox_page")
            if b:
                cells.append({"slot": y.get("slot"), "sub": y.get("sub"), "empty": y.get("cell_type") == "empty",
                              "box": (int(round(W - b[2])), int(round(b[1])), int(round(W - b[0])), int(round(b[3])))})
        out.append({"col": c["col"], "cells": cells})
    return out


def _outside_extent(ink, box, tail: bool) -> int:
    """与框内笔画连着的墨，伸出框下（tail）／框上多少 px。版框横条、细长界栏线（一行墨不足框宽 1/10）不算。"""
    import cv2
    import numpy as np
    x0, y0, x1, y1 = box
    h = y1 - y0
    X0, X1 = max(x0, 0), min(x1, ink.shape[1])
    Y0, Y1 = max(y0 - h, 0), min(y1 + h, ink.shape[0])
    roi = ink[Y0:Y1, X0:X1].astype("uint8")
    if roi.size == 0:
        return 0
    for b in np.where(roi.mean(1) >= 0.6)[0]:
        roi[max(b - 2, 0):b + 3] = 0
    _, lab, st, _ = cv2.connectedComponentsWithStats(roi, 8)
    keep = []
    for i in set(np.unique(lab[y0 - Y0 + 3:y1 - Y0 - 3]).tolist()) - {0}:
        _x, _y, cw, ch, area = st[i]
        if area < 60 or ch > 1.6 * h or (cw <= 8 and ch > 0.6 * h) or (cw > 0.95 * (X1 - X0) and ch < 0.15 * h):
            continue
        keep.append(i)
    if not keep:
        return 0
    per_row = np.isin(lab, keep).sum(1)          # 每行属于这些笔画的墨 px
    thin = max(10, 0.1 * (x1 - x0))              # 细线（界栏、印章边）一行只有几 px：伸出去不算
    edge, step = (y1, 1) if tail else (y0 - 1, -1)
    e = gap = 0
    for k in range(h):
        r = edge + step * k - Y0
        if r < 0 or r >= roi.shape[0]:
            break
        if per_row[r] >= thin:
            e, gap = k + 1, 0
        else:
            gap += 1
            if gap > 5:
                break
    return int(e)


def scan_tail_overrun_final(vol: str, page: int, final: list[dict], ink) -> list[Hit]:
    """列首/列尾字被截：按最终字框量（见模块头）。"""
    hits: list[Hit] = []
    for c in final:
        cs = [x for x in c["cells"] if not x["empty"]]
        if len(cs) < 8:
            continue
        for tag, x in (("首", min(cs, key=lambda t: t["box"][1])), ("末", max(cs, key=lambda t: t["box"][3]))):
            x0, y0, x1, y1 = x["box"]
            h = y1 - y0
            if h < 20 or x1 - x0 < 20:
                continue
            e = _outside_extent(ink, x["box"], tag == "末")
            if e < TAIL_FLAG * h:
                continue
            tier = P0 if e >= TAIL_FIX * h else P1
            note = f"{tag}字框外连着的墨 {e}px＝{e / h:.2f}×框高 {h}（≥{TAIL_FIX}要修、≥{TAIL_FLAG}打旗）"
            if tier == P0:
                band = (y1, y1 + int(1.5 * h)) if tag == "末" else (y0 - int(1.5 * h), y0)
                sd = speck_density(ink, x0, x1, *band)
                if sd is not None and sd >= SPECK_DEMOTE:
                    tier = P1
                    note += f"；框外斑点密度 {sd:.2f}≥{SPECK_DEMOTE}（疑钤印／污渍斑页）P0 降 P1，仍须看图"
            hits.append(Hit(vol, page, c["col"], _slot(x), "tail_overrun", tier, round(e / h, 2), note))
    return hits


def scan_unboxed(vol: str, page: int, final: list[dict], ink) -> list[Hit]:
    """有字没框：列内整字大小、成笔画的墨没有任何字框盖住。版框条、麻点（钤印／污损）不报。"""
    import cv2
    import numpy as np
    H, W = ink.shape
    body = [x["box"] for c in final for x in c["cells"] if not x["empty"] and not x["sub"]]
    if len(body) < 6:
        return []
    h = float(np.median([b[3] - b[1] for b in body]))
    w = float(np.median([b[2] - b[0] for b in body]))
    boxes = [x["box"] for c in final for x in c["cells"]]
    ink8 = ink.astype("uint8")
    free = ink8.copy()
    for x0, y0, x1, y1 in boxes:
        free[max(y0 - 6, 0):y1 + 7, max(x0 - 6, 0):x1 + 7] = 0
    top, bot = min(b[1] for b in boxes), max(b[3] for b in boxes)
    hits: list[Hit] = []
    for c in final:
        cs = [x["box"] for x in c["cells"] if not x["sub"]] or [x["box"] for x in c["cells"]]
        if not cs:
            continue
        cx = float(np.median([(b[0] + b[2]) / 2 for b in cs]))
        X0, X1 = int(max(cx - 0.45 * w, 0)), int(min(cx + 0.45 * w, W))
        Y0, Y1 = int(max(top - 1.6 * h, 0)), int(min(bot + h, H))
        roi = free[Y0:Y1, X0:X1].copy()
        if roi.size == 0:
            continue
        for r in np.where(ink8[Y0:Y1, X0:X1].mean(1) >= 0.75)[0]:      # 版框条
            roi[max(r - 3, 0):r + 4] = 0
        n0, l0, s0, _ = cv2.connectedComponentsWithStats(roi, 8)
        keep = np.zeros(n0, np.uint8)
        for j in range(1, n0):                                          # 去麻点：只留笔画大小的墨块
            _jx, _jy, jw, jh, ja = s0[j]
            if ja >= max(150, 0.012 * w * h) and not (jw > 0.8 * (X1 - X0) and jh < 0.2 * h):
                keep[j] = 1
        roi = keep[l0]
        n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(roi, np.ones((9, 9), np.uint8)), 8)
        for i in range(1, n):
            x, y, cw, ch, _a = st[i]
            sub = roi[y:y + ch, x:x + cw]
            area = int(sub[lab[y:y + ch, x:x + cw] == i].sum())
            if not (cw >= 0.5 * w and 0.3 * h <= ch <= 1.6 * h and area >= 0.09 * w * h and 0.1 <= area / (cw * ch) <= 0.7):
                continue
            bx0, by0, bx1, by1 = int(X0 + x), int(Y0 + y), int(X0 + x + cw), int(Y0 + y + ch)
            if by0 < 20 or (by0 + by1) / 2 > (_frame_bottom(ink8) - 0.15 * h):
                continue
            win = ink8[max(by0 - int(0.6 * h), int(0.2 * h)):min(by1 + int(0.6 * h), H),
                       max(bx0 - int(0.15 * w), 0):min(bx1 + int(0.15 * w), W)]
            if win.size and int((cv2.connectedComponentsWithStats(win, 8)[2][1:, 4] < 60).sum()) > 18:
                continue                                                # 周围一片麻点＝钤印／污损
            m, _l, ss, _c = cv2.connectedComponentsWithStats(ink8[by0:by1, bx0:bx1], 8)
            if m < 2:
                continue
            a = ss[1:, 4]
            big = 1 + int(a.argmax())
            if (a.max() / (w * h) < 0.06 or a[a >= 150].sum() / max(a.sum(), 1) < 0.8 or int((a < 60).sum()) > 25
                    or (ss[big, 3] < 0.12 * h and ss[big, 2] > 0.7 * w)):
                continue
            hits.append(Hit(vol, page, c["col"], "-", "unboxed", P0, round(area / (w * h), 2),
                            f"列内有墨没框：x {bx0}–{bx1}、y {by0}–{by1}（{ch / h:.2f}×字框高），须看图（藏书章大字会误报）"))
    return hits


def _frame_bottom(ink8) -> int:
    """页下部第一条通栏粗线（下版框）的行号；没有就是页高。"""
    import numpy as np
    H = ink8.shape[0]
    rows = np.where(ink8[int(H * 0.7):].mean(1) >= 0.45)[0]
    return int(H * 0.7) + int(rows[0]) if len(rows) else H


def rule_line_cover(ink):
    """每个横坐标在版面纵向 20%–90% 带内有墨的行占比。界栏接近 1，字的竖笔远低于此。
    页面会歪一点：按几档斜率把每 40 行平移后再数，取最好的一档；左右各并 2 px 容线本身的弯。"""
    import numpy as np
    H, W = ink.shape
    band = ink[int(H * 0.2):int(H * 0.9)]
    if not band.shape[0]:
        return np.zeros(W)
    wide = band.copy()
    for k in (1, 2):
        wide[:, k:] |= band[:, :-k]
        wide[:, :-k] |= band[:, k:]
    starts = range(0, wide.shape[0], 40)
    sums = [wide[y:y + 40].sum(axis=0) for y in starts]
    best = np.zeros(W)
    for slope in np.arange(-0.016, 0.0161, 0.002):
        acc = np.zeros(W)
        for y, t in zip(starts, sums):
            dx = int(round(slope * (y - wide.shape[0] / 2)))
            if dx >= 0:
                acc[:W - dx] += t[dx:]
            else:
                acc[-dx:] += t[:W + dx]
        best = np.maximum(best, acc / wide.shape[0])
    return best


def scan_straddle(vol: str, page: int, cols: list[dict], ink, W: int) -> list[Hit]:
    """整页错半列：界栏落在列内大字格框的内部（12%–88%）；同页 ≥3 列才报。"""
    import numpy as np
    cover = rule_line_cover(ink)
    bad = []
    for c in cols:
        boxes = [cell_box(x, W) for x in c["cells"] if x.get("kind") == "char" and not x.get("sub") and x.get("quad_page")]
        if len(boxes) < 2:
            continue
        x0, x1 = float(np.median([b[0] for b in boxes])), float(np.median([b[2] for b in boxes]))
        w = x1 - x0
        a, z = max(int(x0 + STRADDLE_MARGIN * w), 0), min(int(x1 - STRADDLE_MARGIN * w), cover.shape[0])
        if w < 40 or z <= a:
            continue
        i = a + int(cover[a:z].argmax())
        if cover[i] > STRADDLE_FILL:
            bad.append((c["col"], round(float(cover[i]), 2), int(100 * (i - x0) / w)))
    if len(bad) < STRADDLE_MIN_COLS:
        return []
    return [Hit(vol, page, col, "-", "straddle", P0, fill,
                f"格框内 {at}% 处是一条界栏（占版面高 {fill:.2f}），同页 {len(bad)} 列如此：疑整页错半列") for col, fill, at in bad]


def scan_all_cut(vol: str, page: int, cols: list[dict], ink, W: int) -> list[Hit]:
    """正文列：疑切开（格高/列中位<0.55 且邻格>1.4）、疑并格（格高>1.3 中位且格内墨分≥2 段）。列尾拉长的格不报并格。"""
    import numpy as np
    hits: list[Hit] = []
    for c in cols:
        if not c.get("ok", True):
            continue
        ch = [x for x in c["cells"] if x.get("kind") == "char"]
        if len(ch) < 8:
            continue
        hs = np.array([x["quad_page"][2][1] - x["quad_page"][0][1] for x in ch], dtype=float)
        med = float(np.median(hs))
        if med <= 0:
            continue
        xs = [W - q[0] for x in ch for q in x["quad_page"]]
        w = max(xs) - min(xs)
        xa, xb = int(min(xs) + 0.08 * w), int(max(xs) - 0.08 * w)
        for i, x in enumerate(ch):
            r = hs[i] / med
            nb = [hs[j] / med for j in (i - 1, i + 1) if 0 <= j < len(ch)]
            if r < 0.55 and any(v > 1.4 for v in nb):
                hits.append(Hit(vol, page, c["col"], _slot(x), "all_cut", P1, round(float(r), 2), f"疑切开：格高 {r:.2f}×中位，邻格 >1.4×"))
            if r > 1.3 and x.get("slot", 0) < 21:
                ya, yb = int(x["quad_page"][0][1]), int(x["quad_page"][2][1])
                prof = ink[ya:yb, xa:xb].sum(1) >= 2
                runs, s = [], None
                for k, o in enumerate(prof):
                    if o and s is None:
                        s = k
                    if not o and s is not None:
                        runs.append([s, k])
                        s = None
                if s is not None:
                    runs.append([s, len(prof)])
                m: list[list[int]] = []
                for q in runs:
                    if m and q[0] - m[-1][1] < 20:
                        m[-1][1] = q[1]
                    else:
                        m.append(q)
                if len([q for q in m if q[1] - q[0] >= 10]) >= 2:
                    hits.append(Hit(vol, page, c["col"], _slot(x), "all_cut", P1, round(float(r), 2), f"疑并格：格高 {r:.2f}×中位且格内墨≥2 段（段间空≥20px）"))
    return hits


def scan_wide_col(vol: str, page: int, cols: list[dict], W: int | None = None) -> list[Hit]:
    """某列 x 宽 >1.6×本页中位列宽：两物理列并成一列（border_detect 漏竖线）。"""
    ws, info = [], []
    for c in cols:
        xs = [q[0] for x in c["cells"] for q in x["quad_page"]]
        if xs:
            ws.append(max(xs) - min(xs))
            info.append((c["col"], max(xs) - min(xs), len(c["cells"])))
    if len(ws) < 4:
        return []
    m = statistics.median(ws)
    return [Hit(vol, page, col, "-", "wide_col", P0, round(w / m, 2), f"列宽 {w:.0f}＝{w / m:.2f}×本页中位 {m:.0f}（{n} 格）")
            for col, w, n in info if w > WIDE_RATIO * m]


def _runs(mask) -> list[tuple[int, int]]:
    out, s = [], None
    for i, m in enumerate(mask):
        if m and s is None:
            s = i
        if not m and s is not None:
            out.append((s, i - 1))
            s = None
    if s is not None:
        out.append((s, len(mask) - 1))
    return out


def scan_seam(vol: str, page: int, ink) -> list[Hit]:
    """整页通栏细横线（拼缝双横线）：离上/下粗框带 >40px 且横穿首/末行字。"""
    h, w = ink.shape
    x0, x1 = int(w * 0.1), int(w * 0.9)
    prof = ink[:, x0:x1].mean(axis=1)
    hits: list[Hit] = []
    top = _runs(prof[:450] > 0.5)
    bot = [(a + h - 450, e + h - 450) for a, e in _runs(prof[h - 450:] > 0.5)]
    thick = [r for r in top if r[1] - r[0] >= 7]
    if thick:
        be = thick[0][1]
        thin = [r for r in top if r[0] > be + 40 and r[1] - r[0] <= 7]
        if thin:
            a, e = be + 8, thin[0][0] - 4
            dens = float(prof[a:e].mean()) if e > a else 0.0
            hits.append(Hit(vol, page, 0, "top", "seam", P1, round(dens, 3), f"上缝线 y={thin[0][0]}，离粗框 {thin[0][0] - be}px（建议 seam_band_erase／hline_hints top={be + 2}）"))
    thickb = [r for r in bot if r[1] - r[0] >= 7]
    if thickb:
        bs = thickb[-1][0]
        thin = [r for r in bot if r[1] < bs - 40 and r[1] - r[0] <= 7]
        if thin:
            a = thin[-1][1] + 4
            near = [r for r in bot if bs - 40 <= r[1] < bs and r[1] - r[0] <= 7]
            e = (near[-1][0] if near else bs) - 4
            dens = float(prof[a:e].mean()) if e > a else 0.0
            hits.append(Hit(vol, page, 0, "bottom", "seam", P1, round(dens, 3), f"下缝线 y={thin[-1][1]}，离粗框 {bs - thin[-1][1]}px（建议 seam_band_erase）"))
    return hits


def _clusters(prof, min_gap: int) -> list[tuple[int, int]]:
    import numpy as np
    idx = np.nonzero(prof > 0)[0]
    if len(idx) == 0:
        return []
    out, s, p = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - p > min_gap:
            out.append((s, p))
            s = i
        p = i
    out.append((s, p))
    return out


def t3_r1(ink, x0: float, y0: float, x1: float, y1: float, gapmin: float = 0.12, spanmax: float = 0.90) -> dict | None:
    """R1：大字格里其实是并排两个小字（应为夹注 a/b）。返回判据数值（ok 为 True 才算命中）。"""
    sub = ink[int(y0):int(y1), int(x0):int(x1)]
    h, w = sub.shape
    if h < 20 or w < 20:
        return None
    m = int(w * 0.03)
    sub = sub[:, m:w - m]
    colp = sub.sum(axis=0)
    if colp.sum() == 0:
        return None
    cl = _clusters(colp, max(2, int(w * 0.04)))
    cl = [c for c in cl if colp[c[0]:c[1] + 1].sum() >= 0.05 * colp.sum()]
    if len(cl) != 2:
        return None
    (a0, a1), (b0, b1) = cl
    wa, wb_ = a1 - a0 + 1, b1 - b0 + 1
    gap = b0 - a1 - 1
    tot = colp.sum()
    ia, ib = colp[a0:a1 + 1].sum() / tot, colp[b0:b1 + 1].sum() / tot
    span = (b1 - a0 + 1) / w
    import numpy as np
    ha = np.nonzero(sub[:, a0:a1 + 1].sum(axis=1) > 0)[0]
    hb = np.nonzero(sub[:, b0:b1 + 1].sum(axis=1) > 0)[0]
    hha = (ha.max() - ha.min() + 1) / h if len(ha) else 0
    hhb = (hb.max() - hb.min() + 1) / h if len(hb) else 0
    ok = (wa <= 0.58 * w and wb_ <= 0.58 * w and gap >= gapmin * w and ia >= .25 and ib >= .25
          and hha >= .35 and hhb >= .35 and .70 <= span <= spanmax)
    return {"ok": bool(ok), "gap": round(gap / w, 2), "span": round(span, 2), "ia": round(float(ia), 2), "ib": round(float(ib), 2)}


def scan_t3(vol: str, page: int, cols: list[dict], ink, W: int) -> list[Hit]:
    hits: list[Hit] = []
    for col in cols:
        cs = sorted(col["cells"], key=lambda c: c.get("order", 0))
        for i, c in enumerate(cs):
            if c.get("kind") != "char":
                continue
            near = False
            for j in (i - 1, i + 1):
                k = j
                while 0 <= k < len(cs) and cs[k].get("kind") == "blank":
                    k += 1 if j > i else -1
                if 0 <= k < len(cs) and cs[k].get("kind") in ("jiazhu_a", "jiazhu_b"):
                    near = True
            if not near:
                continue
            r = t3_r1(ink, *cell_box(c, W))
            if r and r["ok"]:
                hits.append(Hit(vol, page, col["col"], _slot(c), "t3", P1, r["gap"],
                                f"夹注紧邻的大字格里是并排两个小字：缝 {r['gap']}、跨度 {r['span']}、墨量 {r['ia']}/{r['ib']}（R1）"))
    return hits


# ---------------------------------------------------------------- 整册

def _page_no(f: Path) -> int:
    return int(f.stem[1:])


def _load_cols(f: Path) -> list[dict] | None:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:       # noqa: BLE001
        return None
    cells = d.get("cells", d) if isinstance(d, dict) else None
    return (cells or {}).get("columns") if isinstance(cells, dict) else None


def find_image(images: Path, vol: str, page: int) -> Path | None:
    for name in (f"{vol}/{page}.png", f"{vol}/{page:04d}.png", f"{int(vol)}/{page}.png"):
        p = images / name
        if p.exists():
            return p
    return None


def cv_scripts_root(explicit: str | None = None) -> Path | None:
    for c in (explicit, os.environ.get("GUJI_CV_ROOT"), os.environ.get("GUJI_CV_DIR")):
        if c and (Path(c) / "scripts" / "cellq_scan.py").exists():
            return Path(c)
    try:
        from ._cv import cv_repo
        p = cv_repo()
        if (p / "scripts" / "cellq_scan.py").exists():
            return p
    except Exception:       # noqa: BLE001
        pass
    for p in (Path("/opt/guji-cv-seed"), Path.home() / "open-guji-cv", Path("/home/user/open-guji-cv")):
        if (p / "scripts" / "cellq_scan.py").exists():
            return p
    return None


def run_cellq(vol: str, ws: Path, products: Path, out: Path, cv: Path | None, pages: str = "", net: str = "cellq_v1",
              minimum: float = 0.5) -> tuple[list[dict] | None, str]:
    """跑 cv scripts/cellq_scan.py → 读回 TSV。返回 (行|None, 说明)；None＝没扫（说明写原因）。"""
    if cv is None:
        return None, "找不到 cv 仓的 scripts/cellq_scan.py（设 GUJI_CV_ROOT 或 --cv-root）"
    cmd = [sys.executable, str(cv / "scripts" / "cellq_scan.py"), "-w", str(ws), "--book", vol, "--products", str(products),
           "--net", net, "--min", str(minimum), "--out", str(out)]
    if pages:
        cmd += ["--pages", pages]
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "GUJI_WORKSPACE": str(ws)})
    if r.returncode != 0 or not out.exists():
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["（无输出）"]
        return None, f"cellq_scan 退出 {r.returncode}：{tail[0][:160]}"
    with out.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t")), ""


def cq_hits(vol: str, rows: list[dict]) -> list[Hit]:
    hits = []
    for r in rows:
        if str(r.get("manual") or "0") == "1":
            continue
        mx = float(r["max"])
        if mx < CQ_P1:
            continue
        k = max(("foreign", "trunc", "merge", "split"), key=lambda a: float(r.get(a) or 0))
        hits.append(Hit(vol, int(r["page"]), int(r["col"]), f"{r['slot']}{r.get('sub') or ''}", "cellq", P0 if mx >= CQ_P0 else P1, round(mx, 3),
                        f"cut-gate 质量分 {mx:.3f}（{k}）"))
    return hits


def cq_counts(rows: list[dict]) -> dict:
    mx = [float(r["max"]) for r in rows if str(r.get("manual") or "0") != "1"]
    return {"ge05": sum(1 for v in mx if v >= 0.5), "ge08": sum(1 for v in mx if v >= 0.8), "ge095": sum(1 for v in mx if v >= 0.95)}


def audit(vols: list[str], products: Path, ws: Path, *, images: Path | None = None, scanners=SCANNERS, pages: set[int] | None = None,
          allow: set | None = None, cv_root: str | None = None, workdir: Path | None = None, cq_pages: str = "") -> dict:
    """→ {"hits": [Hit…], "coverage": {册: {扫描器: {...}}}, "totals": {册: 总格数}, "cq": {册: {...}}}。"""
    from . import seg_premain
    images = images or (ws / "data_full")
    workdir = workdir or Path(".")
    allow = allow or set()
    hits: list[Hit] = []
    cov: dict[str, dict[str, dict]] = {}
    totals: dict[str, int] = {}
    cq: dict[str, dict] = {}
    for vol in vols:
        c = cov[vol] = {}
        rs_dir = products / vol / "row_segment"
        files = sorted(rs_dir.glob("p*.json")) if rs_dir.is_dir() else []
        if pages:
            files = [f for f in files if _page_no(f) in pages]
        n_pages = len(files)
        n_img = {k: 0 for k in IMAGE_SCANNERS}
        n_cells = 0
        n_pages_ok = 0
        no_img = n_nonbody = no_final = 0
        for f in files:
            pg = _page_no(f)
            cols = _load_cols(f)
            if cols is None:
                continue
            n_pages_ok += 1
            if not cols:                 # 没切出列的页（表页／封面等整页跳过的非正文页）：没有格可扫，seam 也不扫（表格线会满屏误报）
                n_nonbody += 1
                continue
            n_cells += sum(len(x["cells"]) for x in cols)
            if "wide_col" in scanners:
                hits += scan_wide_col(vol, pg, cols)
            need_img = [s for s in IMAGE_SCANNERS if s in scanners]
            if not need_img:
                continue
            ip = find_image(images, vol, pg)
            if ip is None:
                no_img += 1
                continue
            from PIL import Image
            im = Image.open(ip).convert("L")
            ink = otsu_ink(im)
            W = im.size[0]
            final = (final_boxes(products / vol / "cell_shrink" / f.name, W) or None) if {"tail_overrun", "unboxed"} & set(need_img) else None
            for s in need_img:
                if s in SKIP_PAGES_LE and pg <= SKIP_PAGES_LE[s]:
                    continue
                n_img[s] += 1
                if s in ("tail_overrun", "unboxed") and final is None:
                    no_final += s == "unboxed" or "unboxed" not in need_img
                    if s == "unboxed":
                        n_img[s] -= 1
                        continue
                    hits += scan_tail_overrun(vol, pg, cols, ink, W)
                elif s == "tail_overrun":
                    hits += scan_tail_overrun_final(vol, pg, final, ink)
                elif s == "unboxed":
                    hits += scan_unboxed(vol, pg, final, ink)
                elif s == "straddle":
                    hits += scan_straddle(vol, pg, cols, ink, W)
                elif s == "all_cut":
                    hits += scan_all_cut(vol, pg, cols, ink, W)
                elif s == "seam":
                    hits += scan_seam(vol, pg, ink)
                elif s == "t3":
                    hits += scan_t3(vol, pg, cols, ink, W)
        totals[vol] = n_cells
        for s in scanners:
            if s in ("premain", "cellq"):
                continue
            if n_pages_ok == 0:
                c[s] = {"status": "skipped", "why": f"{rs_dir} 下没读到 row_segment 页", "pages": 0, "of": n_pages}
            elif s == "wide_col":
                c[s] = {"status": "ran", "pages": n_pages_ok - n_nonbody, "of": n_pages, **({"why": f"{n_nonbody} 页无列（非正文）不扫"} if n_nonbody else {})}
            elif n_img[s] == 0 and s == "unboxed" and no_final:
                c[s] = {"status": "skipped", "why": f"{products}/{vol}/cell_shrink 下没读到页", "pages": 0, "of": n_pages}
            elif n_img[s] == 0:
                c[s] = {"status": "skipped", "why": f"原图一页都没找到（{images}/{vol}/<页>.png；先 guji source pull）", "pages": 0, "of": n_pages}
            else:
                why = [f"{no_img} 页缺原图" if no_img else "", f"{n_nonbody} 页无列（非正文）不扫" if n_nonbody else ""]
                if no_final and s == "tail_overrun":
                    why.append(f"{no_final} 页缺 cell_shrink，按行框量（误报多）")
                if no_final and s == "unboxed":
                    why.append(f"{no_final} 页缺 cell_shrink 没扫")
                c[s] = {"status": "ran", "pages": n_img[s], "of": n_pages, **({"why": "；".join(x for x in why if x)} if any(why) else {})}
        if "premain" in scanners:
            read: dict = {}
            rows = seg_premain.run([vol], products, allow, pages, read=read)
            if not read.get(vol, ("", 0))[1]:
                c["premain"] = {"status": "skipped", "why": f"{products}/{vol}/cell_shrink 下没读到页", "pages": 0, "of": n_pages}
            else:
                c["premain"] = {"status": "ran", "pages": read[vol][1], "of": n_pages}
                for b, pg, col, kind, why in rows:
                    hits.append(Hit(vol, pg, col, "-", "premain", P0 if kind in PREMAIN_P0 else P1, 0.0, f"{kind}：{why}"))
        if "cellq" in scanners:
            out = workdir / f"cellq-{vol}.tsv"
            rows, why = run_cellq(vol, ws, products, out, cv_scripts_root(cv_root), cq_pages)
            if rows is None:
                c["cellq"] = {"status": "skipped", "why": why, "pages": 0, "of": n_pages}
            else:
                c["cellq"] = {"status": "ran", "pages": n_pages, "of": n_pages}
                cq[vol] = cq_counts(rows)
                hits += cq_hits(vol, rows)
    return {"hits": hits, "coverage": cov, "totals": totals, "cq": cq}


# ---------------------------------------------------------------- 叠框图与报告

def render_overlay(gray, cols: list[dict], hit: Hit, out: Path, W: int, max_h: int = 760) -> bool:
    """把命中的列（及邻列一半）截出来，叠格框（W−x）：红＝命中格，蓝＝正文，绿＝夹注 a，橙＝夹注 b。"""
    from PIL import Image, ImageDraw
    col = next((c for c in cols if c["col"] == hit.col), None)
    if col is None:
        return False
    im = Image.fromarray(gray).convert("RGB") if not hasattr(gray, "convert") else gray.convert("RGB")
    dr = ImageDraw.Draw(im)
    xs, ys = [], []
    for c in col["cells"]:
        pts = [(W - a, b) for a, b in c["quad_page"]]
        xs += [p[0] for p in pts]
        ys += [p[1] for p in pts]
        hot = _slot(c) == hit.slot
        colr = (255, 0, 0) if hot else {"jiazhu_a": (0, 150, 0), "jiazhu_b": (230, 130, 0)}.get(c.get("kind"), (0, 90, 220))
        dr.polygon(pts, outline=colr, width=3 if hot else 1)
    if not xs:
        return False
    pad = 20
    box = (max(0, int(min(xs)) - pad), max(0, int(min(ys)) - pad), min(im.size[0], int(max(xs)) + pad), min(im.size[1], int(max(ys)) + pad))
    ref = [b for c in col["cells"] if _slot(c) == hit.slot for b in (c["quad_page"][0][1], c["quad_page"][2][1])]
    if ref and (box[3] - box[1]) > 1600:       # 长列只截命中格上下各 6 格高
        mid = sum(ref) / len(ref)
        span = 6 * max(1.0, (max(ref) - min(ref)))
        box = (box[0], max(0, int(mid - span)), box[2], min(im.size[1], int(mid + span)))
    c = im.crop(box)
    if c.height > max_h:
        k = max_h / c.height
        c = c.resize((max(1, int(c.width * k)), max_h))
    out.parent.mkdir(parents=True, exist_ok=True)
    c.save(out)
    return True


def render_overlays(res: dict, products: Path, images: Path, out: Path, limit: int = 40, per_scanner: int = 12) -> list[str]:
    """P0 全出（≤limit），P1 每个扫描器出前几张。返回写出的相对路径。"""
    from PIL import Image
    written: list[str] = []
    picks: list[Hit] = []
    seen: dict[str, int] = {}
    for h in sorted(res["hits"], key=lambda h: (h.tier, -h.score)):
        if h.tier == P0 or seen.get(h.scanner, 0) < per_scanner:
            seen[h.scanner] = seen.get(h.scanner, 0) + 1
            picks.append(h)
        if len(picks) >= limit:
            break
    cache: dict[tuple[str, int], tuple] = {}
    for h in picks:
        if h.col == 0:
            continue
        key = (h.vol, h.page)
        if key not in cache:
            ip = find_image(images, h.vol, h.page)
            cols = _load_cols(products / h.vol / "row_segment" / f"p{h.page:04d}.json")
            cache = {key: (Image.open(ip) if ip else None, cols)}
        im, cols = cache[key]
        if im is None or not cols:
            continue
        name = f"overlay/{h.vol}-p{h.page}-c{h.col}-{h.scanner}-{h.slot}.png"
        if render_overlay(im, cols, h, out / name, im.size[0]):
            written.append(name)
    return written


#: 共性病三项（P1 验收对照，SCADA 12-21：字块过高约 865 列、格高离群约 295 列、对位串错约 272 列）：从 `seg check` 的 列清单.tsv「各项」旗计列数。
#: 字块过高＝CTALL（cell_shrink 字块高 ≥ 本列正文字块中位×1.6，即 premain TALL）；格高离群＝TALL／SHORT（cell_size，并格／拆格）；
#: 对位串错＝ALIGN（cv align_drift；整页提示 ALIGN_PAGE、无逐列参校 ALIGN_NOREF 另列，不进主数）。一列带几种旗各算一次。
COMMON3 = (("字块过高", ("CTALL",)), ("格高离群", ("TALL", "SHORT")), ("对位串错", ("ALIGN",)))
COMMON3_HINT = ("ALIGN_PAGE", "ALIGN_NOREF")


def common3_counts(rows: list[dict]) -> dict:
    """列清单行（列「册:页:列」＋「各项」JSON）→ {"total": 列数, "by_vol": {册: {项: 列数}}, "all": {项: 列数}}。"""
    allc: dict[str, int] = {n: 0 for n, _ in COMMON3}
    allc["对位串错·提示"] = 0
    by: dict[str, dict[str, int]] = {}
    for r in rows:
        vol = str(r.get("列", "")).split(":")[0]
        try:
            cn = json.loads(r.get("各项") or "{}")
        except ValueError:
            continue
        d = by.setdefault(vol, {k: 0 for k in allc})
        for name, flags in COMMON3:
            if any(cn.get(f) for f in flags):
                d[name] += 1
                allc[name] += 1
        if any(cn.get(f) for f in COMMON3_HINT):
            d["对位串错·提示"] += 1
            allc["对位串错·提示"] += 1
    return {"total": len(rows), "all": allc, "by_vol": by}


def read_col_list(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def render_common3(c3: dict) -> list[str]:
    L = ["## 共性病三项（P1 前后对照；口径见 seg_audit.COMMON3）", "", "| 册 | " + " | ".join(list(c3["all"])) + " |", "|---|" + "---|" * len(c3["all"])]
    for v, d in sorted(c3["by_vol"].items()):
        L.append(f"| {v} | " + " | ".join(str(d[k]) for k in c3["all"]) + " |")
    L.append("| **合计** | " + " | ".join(f"**{c3['all'][k]}**" for k in c3["all"]) + " |")
    L += ["", f"（列清单共 {c3['total']} 列；一列带几种旗各算一次；「对位串错·提示」＝整页对不上或无逐列参校，不进主数。）", ""]
    return L


def render_report(res: dict, vols: list[str], overlays: list[str], cells_split: dict | None = None) -> str:
    hits: list[Hit] = res["hits"]
    p0 = [h for h in hits if h.tier == P0]
    L = ["# 首跑出口自检（seg audit）", ""]
    if p0:
        cols = len({(h.vol, h.page, h.col) for h in p0})
        L.append(f"**结论：不建议标 main**——P0 命中 {len(p0)} 条（{cols} 列）。P0 看图确认后钉子／修算法，或把无害的列写进放行清单。")
    else:
        L.append("**结论：无 P0 命中**（不代表没问题：先看下面「覆盖」里有没有「没扫」，P1 还要抽看）。")
    L += ["", "## 覆盖（零命中 ≠ 没扫）", "", "| 册 | 格数 | " + " | ".join(SCANNERS) + " |", "|---|---|" + "---|" * len(SCANNERS)]
    n_by = {}
    for h in hits:
        n_by[(h.vol, h.scanner)] = n_by.get((h.vol, h.scanner), 0) + 1
    for v in vols:
        cells = []
        for s in SCANNERS:
            c = res["coverage"][v].get(s)
            if c is None:
                cells.append("—")
            elif c["status"] == "skipped":
                cells.append(f"**没扫**：{c['why']}")
            else:
                n = n_by.get((v, s), 0)
                cells.append((f"命中 {n}" if n else "零命中") + f"（{c['pages']}/{c['of']} 页）")
        L.append(f"| {v} | {res['totals'].get(v, 0)} | " + " | ".join(cells) + " |")
    if res.get("cq"):
        L += ["", "## cut-gate 质量分分布（cellq_v1）", "", "| 册 | ≥0.5 | ≥0.8 | ≥0.95 | 占总格数（≥0.5） |", "|---|---|---|---|---|"]
        for v, c in res["cq"].items():
            t = res["totals"].get(v) or 0
            L.append(f"| {v} | {c['ge05']} | {c['ge08']} | {c['ge095']} | {c['ge05'] / t:.2%} |" if t else f"| {v} | {c['ge05']} | {c['ge08']} | {c['ge095']} | — |")
    if cells_split:
        L += ["", "## 待审里的切分类占比（pending-stats cells.tsv × cellq）", "",
              f"- P-SEG（原因 seg_*）：{cells_split['p_seg']}；P-MISS（cut-gate≥0.5 且原因非 seg_*）：{cells_split['p_miss']}；"
              f"待审 {cells_split['n']}，**切分类占比 {cells_split['share']:.1%}**；cq 未覆盖的册：{'、'.join(cells_split['cq_missing_vols']) or '无'}"]
    for tier, title in ((P0, "P0（不建议标 main）"), (P1, "P1（看图抽查）")):
        rows = [h for h in hits if h.tier == tier]
        L += ["", f"## {title}：{len(rows)} 条", ""]
        if not rows:
            L.append("无。")
            continue
        by: dict[str, list[Hit]] = {}
        for h in rows:
            by.setdefault(h.scanner, []).append(h)
        for s, hs in by.items():
            L += [f"### {s}（{len(hs)}）", "", "| 册:页:列:格 | 分/比 | 说明 |", "|---|---|---|"]
            for h in sorted(hs, key=lambda h: -h.score)[:40]:
                L.append(f"| {h.vol}:{h.page}:{h.col}:{h.slot} | {h.score} | {h.note} |")
            if len(hs) > 40:
                L.append(f"| …另 {len(hs) - 40} 条见 hits.tsv | | |")
            L.append("")
    if res.get("common3"):
        L += render_common3(res["common3"])
    if overlays:
        L += ["## 叠框图", ""] + [f"- {o}" for o in overlays]
    return "\n".join(L) + "\n"


def write_outputs(res: dict, vols: list[str], out: Path, overlays: list[str], cells_split: dict | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    hits: list[Hit] = res["hits"]
    with (out / "hits.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["册", "页", "列", "格", "扫描器", "分档", "分", "说明"])
        for h in sorted(hits, key=lambda h: (h.tier, h.vol, h.page, h.col)):
            w.writerow([h.vol, h.page, h.col, h.slot, h.scanner, h.tier, h.score, h.note])
    summary = {"vols": vols, "n_p0": sum(h.tier == P0 for h in hits), "n_p1": sum(h.tier == P1 for h in hits),
               "coverage": res["coverage"], "totals": res["totals"], "cq": res["cq"], "pending_split": cells_split, "common3": res.get("common3"),
               "skipped": sorted({f"{v}:{s}" for v, d in res["coverage"].items() for s, c in d.items() if c["status"] == "skipped"})}
    if "pages_filter" in res:
        summary["pages_filter"] = res["pages_filter"]
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.md").write_text(render_report(res, vols, overlays, cells_split), encoding="utf-8")
