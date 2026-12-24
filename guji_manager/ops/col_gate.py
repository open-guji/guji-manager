"""R6 整页／整列丢字检查（GUJI-661）：Step3 切完后，拿原图的墨对一遍切出来的列与格。

两种毛病，两把尺子，都只读 Step3 产物（`cells`）和原图，不依赖 Step4 以后：

* `col_missing` 整列没切出：版心里有一条够宽、够黑的竖带，落在所有已切列的横向范围之外
  （vol03 57:1 那种）。先用「又细又长」的开运算抹掉界行与版框，再看剩下的墨在 x 上的分布。
* `dropped` 丢字：某列的列带里，有「单字墨段」（高 0.45–1.35 格，口径与
  `scripts/eval_char_drop.col_runs` 一致）没被任何非 blank 格盖住一半（窄切、整列错位、
  格被记成空，都落在这一类）。

只报告，不改产物；出口闸（`collect_exit`）据此要求「每一条要么修好，要么登记 `seg_bad` 交 M10」。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import os
import cv2
import numpy as np

from .._cv import imread as cv_imread

BIN_THR = 128           # 灰度低于此算墨（殿本 1-bit，0 = 墨）
RUN_INK = 0.06          # 行墨占列带宽这么多才算有墨（同 eval_char_drop）
RUN_MIN_H = 14
RUN_GAP = 6
SEG_LO, SEG_HI = 0.45, 1.35
COVER = 0.5
FILL_LO, FILL_HI = 0.10, 0.55   # 墨段填充率：低于下限是污渍碎点，高于上限是版框粗条
THICK = 21               # 抹掉比这更粗的黑块（笔画粗约 8–14 px，版框折角 30 px 以上）
EXTENT_MIN = 0.45        # 墨段横向跨度占列带宽的下限
LCC_MIN = 0.05           # 最大连通体占墨段框的比例下限（字的笔画连成大块，污渍不会）
MISSING_W = 0.6         # 竖带宽度 ≥ 这么多倍列宽才算「一列」
MISSING_INK = 0.75      # 竖带墨量 ≥ 这么多倍「中位列」墨量（真缺一列约 1 倍；书口边缘字约 0.5–0.7）
BAR_FILL = 0.70          # 剪掉黑条行后，原图里墨段框的整体墨占比仍 ≥ 此值：黑块，不算丢字（字框一般 0.15–0.6）
BAR_PAD = 41             # ① 抹条时纵向多放宽的像素（黑条毛边）
BAR_ROW_COV = 0.92       # 一行里墨占列带宽 ≥ 此值算「黑条行」（版框上下黑条，字的横画远不到这么宽）
EDGE_MARGIN = 0.12      # 列的横向范围两侧各放宽这么多倍列宽再判「在外」


@dataclass
class Finding:
    kind: str                       # col_missing | dropped
    page: int
    col: int | None = None
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"kind": self.kind, "page": self.page, "col": self.col, **self.detail}


def _runs(proj: np.ndarray, width: float, cell_h: float) -> list[tuple[int, int]]:
    on = proj > width * RUN_INK
    out, s = [], None
    for y, v in enumerate(on):
        if v and s is None:
            s = y
        if not v and s is not None:
            out.append([s, y])
            s = None
    if s is not None:
        out.append([s, len(on)])
    out = [r for r in out if r[1] - r[0] >= RUN_MIN_H]
    merged: list[list[int]] = []
    for r in out:
        if merged and r[0] - merged[-1][1] <= RUN_GAP:
            merged[-1][1] = r[1]
        else:
            merged.append(list(r))
    return [(r[0], r[1]) for r in merged if SEG_LO * cell_h <= r[1] - r[0] <= SEG_HI * cell_h]


def _charlike(box: np.ndarray) -> bool:
    """墨段像不像字：污渍是碎点（最大连通体占不到框的一小块），版框粗条是大黑块（填充率过高）。"""
    fill = float(box.mean())
    if not (FILL_LO <= fill <= FILL_HI):
        return False
    xs = np.where(box.sum(axis=0) >= 2)[0]
    if xs.size == 0 or (xs[-1] - xs[0] + 1) / box.shape[1] < EXTENT_MIN:
        return False                       # 窄竖条（版框折角的竖边）不是字
    n, _, stats, _ = cv2.connectedComponentsWithStats(box, connectivity=8)
    big = int(stats[1:, cv2.CC_STAT_AREA].max()) if n > 1 else 0
    return big / box.size >= LCC_MIN


def _trim_frame_bar(raw: np.ndarray, r0: int, r1: int, period: float) -> tuple[int, int] | None:
    """墨段 [r0, r1) 在原图（抹条前）里，上下两头连着的版框黑条行（整行墨占列带宽 ≥ BAR_ROW_COV）先剪掉，
    剩下的还够一个字高、墨占比也不是黑块，才算丢字；返回剪后的 (r0, r1)，没了返回 None。
    列框纵向范围伸进版框黑条时，抹条后的残边会被当成「丢字」；黑条旁真有字没接住的，字本身仍留着。"""
    cov = raw[r0:r1].mean(axis=1)
    bar = cov >= BAR_ROW_COV
    a, b = 0, len(cov)
    while a < b and bar[a]:
        a += 1
    while b > a and bar[b - 1]:
        b -= 1
    if b - a < SEG_LO * period:
        return None
    if float(raw[r0 + a:r0 + b].mean()) >= BAR_FILL:
        return None                      # 半透明的黑块（黑条被刷淡、粗点密布），也不是字
    return r0 + a, r0 + b


def _column_geometry(cols: list[dict], width: int) -> list[dict]:
    """每列在原图上的横向范围与有字格的 y 区间（非 blank 的格：正文与夹注）。

    Step3 的 `quad_page` 横向是镜像的（页内从右往左数列，x 按 `宽 − x` 记），读原图要翻回来。"""
    out = []
    for c in cols:
        xs, ys, chars = [], [], []
        for ce in c.get("cells") or []:
            q = ce.get("quad_page")
            if not q:
                continue
            qx = [p[0] for p in q]
            qy = [p[1] for p in q]
            xs += qx
            ys += qy
            if ce.get("kind") != "blank":
                chars.append((min(qy), max(qy)))
        if xs:
            out.append({"col": c.get("col"), "x0": width - max(xs), "x1": width - min(xs), "y0": min(ys), "y1": max(ys),
                        "chars": chars})
    return out


def _ink(gray: np.ndarray) -> np.ndarray:
    return (gray < BIN_THR).astype(np.uint8)


def check_page(gray: np.ndarray, page: int, step3: dict) -> list[Finding]:
    """`step3` 是 row_segment 产物里的 `cells`（含 `columns`、`period`）。"""
    cols = step3.get("columns") or []
    period = float(step3.get("period") or 0)
    ink = _ink(gray)
    H, W = ink.shape
    geo = _column_geometry(cols, W)
    if not geo or period <= 0:
        return []
    out: list[Finding] = []
    widths = sorted(g["x1"] - g["x0"] for g in geo)
    cw = float(widths[len(widths) // 2])
    top = int(max(0, min(g["y0"] for g in geo)))
    bot = int(min(H, max(g["y1"] for g in geo)))

    # ① 丢字：列带内的单字墨段没被字格接住。先抹掉横向粗条（版框折角、界行横线），不然框条会被当成一个字
    bars = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(cw * 0.9), 5)))
    blobs = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((THICK, THICK), np.uint8))   # 比笔画粗得多的黑块：版框折角
    ink0 = ink                                  # 抹条前的原图墨，判「是不是版框黑条」用
    barmask = np.maximum(bars, blobs)
    ink = ink & (1 - cv2.dilate(barmask, np.ones((9, 9), np.uint8)))
    # 丢字（①）另用纵向放宽的抹条：黑条被刷淡、边缘毛糙，抹条后留下一圈残边，会被当成半个字
    wide = cv2.morphologyEx(ink0, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(cw * 0.5), 25)))   # 又宽又厚的黑块（刷淡的黑条）；字的横画没有这么厚
    ink_d = ink & (1 - cv2.dilate(np.maximum(bars, wide), np.ones((BAR_PAD, 9), np.uint8)))
    for g in geo:
        x0, x1 = int(max(0, g["x0"])) + 4, int(min(W, g["x1"])) - 4
        if x1 - x0 < 8:
            continue
        proj = ink_d[:, x0:x1].sum(axis=1).astype(float)
        cov = np.zeros(H, dtype=bool)
        for a, b in g["chars"]:
            cov[int(max(0, a)):int(min(H, b))] = True
        lost = []
        for r in _runs(proj, float(x1 - x0), period):
            if cov[r[0]:r[1]].mean() >= COVER or not _charlike(ink_d[r[0]:r[1], x0:x1]):
                continue
            t = _trim_frame_bar(ink0[:, x0:x1], r[0], r[1], period)
            if t is not None and cov[t[0]:t[1]].mean() < COVER:
                lost.append(t)
        if lost:
            out.append(Finding("dropped", page, g["col"], {"n": len(lost), "runs": [list(map(int, r)) for r in lost[:8]]}))

    # ② 整列没切出：抹掉界行／版框后，框内、已切列之外还有够黑够宽的竖带
    body = ink[top:bot]
    kh = max(15, int(period * 1.5))
    lines = cv2.morphologyEx(body, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh)))
    lproj = lines.sum(axis=0).astype(float)
    tall = np.where(lproj > 0.6 * body.shape[0])[0]       # 贯穿版心的竖线 = 版框
    gx0, gx1 = min(g["x0"] for g in geo), max(g["x1"] for g in geo)
    left = [int(t) for t in tall if t <= gx0 + 0.1 * cw]
    right = [int(t) for t in tall if t >= gx1 - 0.1 * cw]
    frame_l = max(left) if left else 0          # 最靠内的那条版框线；找不到就不设界
    frame_r = min(right) if right else W
    thick = cv2.dilate(lines, np.ones((1, 7), np.uint8))
    text = body & (1 - thick)
    xproj = text.sum(axis=0).astype(float)
    inside = np.zeros(W, dtype=bool)
    for g in geo:
        inside[int(max(0, g["x0"] - EDGE_MARGIN * cw)):int(min(W, g["x1"] + EDGE_MARGIN * cw))] = True
    col_mass = sorted(float(xproj[int(max(0, g["x0"])):int(min(W, g["x1"]))].sum()) for g in geo)
    med_mass = col_mass[len(col_mass) // 2] or 1.0
    k = max(3, int(cw * 0.08))
    sm = np.convolve(xproj, np.ones(k) / k, mode="same")
    on = (sm > float(body.shape[0]) * 0.02) & ~inside
    on[: frame_l + 1] = False
    on[frame_r:] = False
    s = None
    for x in range(W + 1):
        v = on[x] if x < W else False
        if v and s is None:
            s = x
        elif not v and s is not None:
            w = x - s
            mass = float(xproj[s:x].sum())
            if w >= MISSING_W * cw and mass >= MISSING_INK * med_mass:
                out.append(Finding("col_missing", page, None, {"x0": s, "x1": x, "mass_ratio": round(mass / med_mass, 2), "page_w": W}))
            s = None
    return out


EDGE_BAND_MIN = 6        # 书口带：同一位置的窄条至少在这么多页出现
EDGE_BAND_FRAC = 0.05    # 且至少占扫描页数的这个比例
EDGE_BAND_TOL = 0.7      # 位置容差（占条宽的比例；各页扫描偏移不一，书口 x 会飘约半个条宽）


def drop_stable_edge_bands(found: list[dict], n_pages: int) -> tuple[list[dict], list[dict]]:
    """整册里反复出现在同一位置的「整列没切出」窄条＝书口、版框外墨等版面结构，不是漏列：→ (留下的, 排除的)。

    漏列是个别页的事，位置跟着那页的列走；书口／框外墨在整册里 x 位置固定、几十页都有。
    只排除位置稳定的（左右各自聚类，条的 x0、x1 都落在簇中位数 ±EDGE_BAND_TOL×条宽内），簇太小的一律保留；
    条所在页有切出字的列落在条里则本来就不会报，所以「那些页里没有切出字」已由判法保证。"""
    cm = [f for f in found if f["kind"] == "col_missing" and f.get("page_w")]
    need = max(EDGE_BAND_MIN, int(EDGE_BAND_FRAC * n_pages))
    drop: set[int] = set()
    for side in (0, 1):
        items = sorted([f for f in cm if (((f["x0"] + f["x1"]) / 2) > f["page_w"] / 2) == bool(side)], key=lambda f: f["x0"])
        i = 0
        while i < len(items):
            j = i
            w = items[i]["x1"] - items[i]["x0"]
            while j + 1 < len(items) and items[j + 1]["x0"] - items[i]["x0"] <= EDGE_BAND_TOL * max(w, 1):
                j += 1
            grp = items[i:j + 1]
            xs0 = sorted(f["x0"] for f in grp)
            xs1 = sorted(f["x1"] for f in grp)
            m0, m1 = xs0[len(xs0) // 2], xs1[len(xs1) // 2]
            tol = EDGE_BAND_TOL * max(m1 - m0, 1)
            core = [f for f in grp if abs(f["x0"] - m0) <= tol and abs(f["x1"] - m1) <= tol]
            if len({f["page"] for f in core}) >= need:
                drop |= {id(f) for f in core}
            i = j + 1
    keep = [f for f in found if id(f) not in drop]
    return keep, [f for f in found if id(f) in drop]


def scan_book(book: str, pages: list[int] | None = None, store=None, *, edge_bands: bool | None = None) -> tuple[list[dict], int]:
    """整册（或指定页）扫一遍：→ (findings 的 dict 列表, 扫了几页)。读 Step3 `row_segment` 产物与原图。"""
    from .._cv import load_book
    from .._cv import ProductStore
    if edge_bands is None:
        edge_bands = (not pages) and os.environ.get("GUJI_COL_GATE_EDGE_BANDS") == "1"        # 缺省关（12-24 报告线还要补条件和测试）；=1 才排除书口带
    bk = load_book(book)
    st = store or ProductStore()
    keys = [f"p{p:04d}" for p in pages] if pages else st.keys(book, "row_segment")
    found: list[dict] = []
    n = 0
    from .. import faint_read as FR
    from ..round_check import _book_yaml
    fcfg = FR.faint_cfg(_book_yaml(book))      # 册配置 faint_binarize 点名的淡印页：读图转黑白，与 cv 同口径
    for k in keys:
        prod = st.read_raw(book, "row_segment", k)
        page = int(k[1:])
        try:
            img = FR.apply(cv_imread(str(bk.raw_path(page)), cv2.IMREAD_GRAYSCALE), page, fcfg)
        except FileNotFoundError:   # 缺原图同旧口径（cv2.imread 返回 None）：跳过
            img = None
        if prod is None or img is None:
            continue
        n += 1
        found += [f.as_dict() for f in check_page(img, page, prod["cells"])]
    if edge_bands:
        found, _ = drop_stable_edge_bands(found, n)
    return found, n
