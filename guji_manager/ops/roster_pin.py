"""衔名页单列「按已知字数分格」起钉（GM2 12-25）：这类页文字高度重复（衔名、校官、卷题固定），
一列里「大字 N 个＋小字 M 个」字数已知时，用整列墨的纵向投影：总长按大／小字等比例均分，每个切点在 ±0.3 字距内吸附到墨投影的谷底，
得到逐字框，换到列图坐标写成 seg-pin 草稿。不是切分规则：只出钉，人看叠图核一遍才 ``--write``；钉格仍是 □／待审的原料。
runs 写法：``7b,4s`` ＝ 大字 7＋小字 4（b＝大 s＝小）。夹注两行（a／b）的列不在这里，走 title-pin。"""
from __future__ import annotations

import re

SMALL_RATIO = 0.82     # 小字字距 / 大字字距（史記 05 p1 第 3 列实测 0.80–0.85）


def parse_runs(s: str) -> list[tuple[int, str]]:
    out = []
    for part in s.replace("，", ",").split(","):
        m = re.fullmatch(r"\s*(\d+)\s*([bsBS大小])\s*", part)
        if not m:
            raise ValueError(f"runs 写法 N[b|s]，如 7b,4s；读不懂「{part}」")
        out.append((int(m.group(1)), "big" if m.group(2) in "bB大" else "small"))
    if not out:
        raise ValueError("runs 为空")
    return out


def fit_cuts(prof, runs, ratio: float = SMALL_RATIO, snap: float = 0.3) -> list[float]:
    """prof：这一列的纵向墨投影（已平滑）。返回 n+1 个切点（相对 prof 起点）。"""
    import numpy as np
    ys = np.where(prof > 2)[0]
    if len(ys) == 0:
        raise ValueError("这一列没有墨")
    a, b = int(ys[0]), int(ys[-1]) + 1
    nb = sum(n for n, k in runs if k == "big")
    ns = sum(n for n, k in runs if k == "small")
    pb = (b - a) / (nb + ratio * ns)
    cuts = [float(a)]
    for n, k in runs:
        for _ in range(n):
            cuts.append(cuts[-1] + (pb if k == "big" else pb * ratio))
    cuts[-1] = float(b)
    out = [cuts[0]]
    for i in range(1, len(cuts) - 1):
        pitch = (cuts[i + 1] - cuts[i - 1]) / 2
        lo = int(max(out[-1] + 0.5 * pitch, cuts[i] - snap * pitch))
        hi = int(min(cuts[i] + snap * pitch, b - 1))
        seg = prof[lo:max(hi, lo + 1)]
        out.append(float(lo + int(np.argmin(seg))) if len(seg) else cuts[i])
    out.append(cuts[-1])
    return out


def build(book: str, page: int, col: int, runs, store=None):
    """返回 (Draft, 说明列表)。不写盘。"""
    import cv2
    import numpy as np
    from .._cv import ColumnMapper, ProductStore, load_book, page_key, special_page_mod as sp
    from .._cv import steps as _s  # noqa: F401
    from ..colview import merged_windows
    from ..seg_pin import Draft, PinError
    from .title_leaf_pin import _affine_page_to_col
    st = store or ProductStore()
    gray = cv2.imread(str(load_book(book).raw_path(page)), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise PinError(f"{book} p{page} 读不到原图")
    pw = merged_windows(st, book, page_key(page))
    rec = None if pw is None else pw.column(col)
    if rec is None:
        raise PinError(f"{book} p{page} 没有第 {col} 列的 column_warp 产物：先跑到 column_warp")
    mp = ColumnMapper.of(pw.page_size[0], rec)
    M, res = _affine_page_to_col(mp, int(mp.out_w), int(mp.out_h))
    lay = sp.guanxian_layout(gray)
    cx = mp.to_page_tl(float(mp.out_w) / 2, float(mp.out_h) / 2)[0]
    bands = (lay or {}).get("bands") or []
    if not bands:
        raise PinError(f"{book} p{page} 量不出短列（guanxian_layout 无 bands）")
    bx0, bx1, by0, by1 = min(bands, key=lambda b: abs((b[0] + b[1]) / 2 - cx))
    if abs((bx0 + bx1) / 2 - cx) > 0.6 * (bx1 - bx0) + 40:
        raise PinError(f"{book} p{page} 第 {col} 列在页面上找不到对应的短列（列心 x={cx:.0f}，最近的短列 {bx0}–{bx1}）")
    pad = 12
    y0, y1 = max(by0 - 40, 0), min(by1 + 40, gray.shape[0])
    ink = (gray[y0:y1, bx0 - pad:bx1 + pad] < 128).astype(np.float32)
    prof = cv2.GaussianBlur(ink.sum(1).reshape(-1, 1), (1, 9), 0).ravel()
    cuts = [y0 + c for c in fit_cuts(prof, runs)]
    cells = []
    for i in range(len(cuts) - 1):
        p0 = [bx0 - pad, cuts[i], 1.0] @ M
        p1 = [bx1 + pad, cuts[i + 1], 1.0] @ M
        cells.append({"slot": i + 1, "sub": None, "kind": "char",
                      "x0": round(float(min(p0[0], p1[0])), 1), "x1": round(float(max(p0[0], p1[0])), 1),
                      "y0": round(float(min(p0[1], p1[1])), 1), "y1": round(float(max(p0[1], p1[1])), 1)})
    notes = [f"页→列图仿射拟合最大残差 {res:.1f}px" + ("（偏大，叠图要细看）" if res > 6 else ""),
             f"短列 x {bx0}–{bx1}，按 {'，'.join(f'{n}{k}' for n, k in runs)} 分出 {len(cells)} 格（总长均分＋谷底吸附，要看叠图）"]
    cxr = (min(c["x0"] for c in cells), max(c["x1"] for c in cells))
    return Draft(book, page, col, cells, cxr, "roster_text_fit", [c["slot"] for c in cells]), notes
