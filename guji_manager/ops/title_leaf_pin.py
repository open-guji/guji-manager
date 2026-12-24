"""官衔页「书名叶」逐字框钉：大字（欽定四庫全書）一栏，小字（史部、书名卷次）在旁，算法切不稳，由识别结果直接写整列钉。

流程：cv `special_page.title_leaf_boxes` 在原图上量出每个字块（页面坐标）→ 用 column_warp 的列窗反算映射把框换到列图坐标
→ 草稿 `seg-pin` 条目（kind 全 char，大字自上而下、小字右行先左行后）→ 叠框图给人看一次 → `--write` 才写本机钉子。
钉子格都是 □／待审的原料，不直接落正文。
"""
from __future__ import annotations

from pathlib import Path
import os

FLIP_X = os.environ.get("GUJI_TITLEPIN_FLIP") == "1"


def _affine_page_to_col(mapper, out_w: int, out_h: int):
    import numpy as np
    xs = np.linspace(0, max(out_w - 1, 1), 7)
    ys = np.linspace(0, max(out_h - 1, 1), 15)
    src, dst = [], []
    for y in ys:
        for x in xs:
            px, py = mapper.to_page_tl(float(x), float(y))
            src.append([px, py, 1.0])
            dst.append([x, y])
    A = np.asarray(src)
    B = np.asarray(dst)
    M, *_ = np.linalg.lstsq(A, B, rcond=None)
    res = float(np.abs(A @ M - B).max())
    return M, res


def build(book: str, page: int, col: int = 1, store=None):
    """返回 (Draft, 说明列表)。不写盘。"""
    import cv2
    from open_guji_cv.detectors import special_page as sp
    from open_guji_cv.steps._warpmap import ColumnMapper
    from .._cv import ProductStore, load_book, page_key
    from .._cv import steps as _s  # noqa: F401
    from ..colview import merged_windows
    from ..seg_pin import Draft, PinError
    st = store or ProductStore()
    gray = cv2.imread(str(load_book(book).raw_path(page)), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise PinError(f"{book} p{page} 读不到原图")
    boxes = sp.title_leaf_boxes(gray)
    if not boxes:
        raise PinError(f"{book} p{page} 不是书名叶（或框内没量出字块），不起稿")
    pw = merged_windows(st, book, page_key(page))
    rec = None if pw is None else pw.column(col)
    if rec is None:
        raise PinError(f"{book} p{page} 没有第 {col} 列的 column_warp 产物：先跑到 column_warp")
    page_w = pw.page_size[0]
    mp = ColumnMapper.of(page_w, rec)
    M, res = _affine_page_to_col(mp, int(mp.out_w), int(mp.out_h))
    notes = [f"页→列图仿射拟合最大残差 {res:.1f}px" + ("（偏大，叠图要细看）" if res > 6 else "")]
    cells = []
    # 整列钉的格号要自上而下：大字在前，小字（两三行并排）按 y 再按右到左排。格号顺序≠读序，这几格字走 □／待审、没有整理本对位，
    # 读序由人看图补（叠图上标了格号）。
    big = [b for b in boxes if b["kind"] == "big"]
    small = sorted((b for b in boxes if b["kind"] == "small"), key=lambda b: (b["y0"] // 20, -b["x0"]))
    boxes = big + small
    for i, b in enumerate(boxes, 1):
        (x0, y0), (x1, y1) = [(float(a), float(c)) for a, c in
                              ((b["x0"], b["y0"]), (b["x1"], b["y1"]))]
        p0 = [x0, y0, 1.0] @ M
        p1 = [x1, y1, 1.0] @ M
        xa, xb = float(min(p0[0], p1[0])), float(max(p0[0], p1[0]))
        if FLIP_X:
            xa, xb = float(mp.out_w) - xb, float(mp.out_w) - xa
        cells.append({"slot": i, "sub": None, "kind": "char",
                      "x0": round(xa, 1), "x1": round(xb, 1),
                      "y0": round(float(min(p0[1], p1[1])), 1), "y1": round(float(max(p0[1], p1[1])), 1)})
    nb = sum(b["kind"] == "big" for b in boxes)
    small_c = sorted(cells[nb:], key=lambda c: (c["y0"], -c["x0"]))
    for i, c in enumerate(cells[:nb] + small_c, 1):
        c["slot"] = i
    cells = cells[:nb] + small_c
    notes.append(f"{sum(b['kind'] == 'big' for b in boxes)} 个大字＋{sum(b['kind'] == 'small' for b in boxes)} 个小字块")
    cx = (min(c["x0"] for c in cells), max(c["x1"] for c in cells))
    return Draft(book, page, col, cells, cx, "title_leaf_boxes", [c["slot"] for c in cells]), notes
