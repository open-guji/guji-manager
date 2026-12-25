"""官衔页「书名叶」逐字框钉：大字（欽定四庫全書）一栏，小字（史部、书名卷次）在旁，算法切不稳，由识别结果直接写整列钉。

流程：cv `special_page.title_leaf_boxes` 在原图上量出每个字块（页面坐标）→ 用 column_warp 的列窗反算映射把框换到列图坐标
→ 草稿 `seg-pin` 条目（kind 全 char，大字自上而下、小字右行先左行后）→ 叠框图给人看一次 → `--write` 才写本机钉子。
钉子格都是 □／待审的原料，不直接落正文。
"""
from __future__ import annotations

from pathlib import Path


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


def _cx(b):
    return (b["x0"] + b["x1"]) / 2.0


def assign_slots(boxes: list[dict]) -> tuple[list[dict], str]:
    """页面坐标字块 → 按读序编好格号的格（仍是页面坐标，字段 slot／sub／kind／x0…y1）＋版式说明。

    读序：大字一行（自上而下，孤立的污点格按 y 插在其中），然后小字：右行 a、左行 b 两行（夹注 a／b，同 slot 共一个格位）；
    左行下面再嵌套两条短行（书名卷次「七十九至／八十一」），写成 ba／bb（嵌套格号从嵌套起始格逻辑地数）。
    小字行数对不上这三种形态时退回「按 y 再右到左」编号（kind 全 char），说明里写明读序要人看图补。"""
    big = [b for b in boxes if b["kind"] == "big"]
    small = [b for b in boxes if b["kind"] == "small"]
    cells: list[dict] = []

    def cell(b, slot, sub, kind):
        return {"slot": slot, "sub": sub, "kind": kind, "x0": b["x0"], "y0": b["y0"], "x1": b["x1"], "y1": b["y1"]}

    if not small:
        for i, b in enumerate(sorted(big, key=lambda b: b["y0"]), 1):
            cells.append(cell(b, i, None, "char"))
        return cells, "只有大字"
    mw = sorted(b["x1"] - b["x0"] for b in small)[len(small) // 2]
    mh = sorted(b["y1"] - b["y0"] for b in small)[len(small) // 2]
    # 孤立污点：比常见字窄一大截，或整块落在小字区顶部以上一个字高（污点多在大字旁）。先摘出来，免得并进邻行
    q1 = sorted(b["y0"] for b in small)[len(small) // 4]
    strays = [b for b in small if (b["x1"] - b["x0"]) < 0.55 * mw or b["y1"] < q1 - 0.3 * mh]
    small = [b for b in small if b not in strays]
    if not small:
        small, strays = strays, []
    lines: list[list[dict]] = []
    for b in sorted(small, key=lambda b: -_cx(b)):
        for ln in lines:
            if abs(_cx(b) - sum(_cx(q) for q in ln) / len(ln)) <= 0.2 * mw:
                ln.append(b)
                break
        else:
            lines.append([b])
    for ln in lines:
        ln.sort(key=lambda q: q["y0"])
    lines.sort(key=lambda ln: -sum(_cx(q) for q in ln) / len(ln))
    top = min(q["y0"] for ln in lines for q in ln)
    prim = [ln for ln in lines if ln[0]["y0"] <= top + 0.6 * mh]
    sec = [ln for ln in lines if ln not in prim]
    layout = None
    if len(prim) == 2 and len(sec) in (0, 2) and (not sec or all(
            ln[0]["y0"] > prim[1][-1]["y1"] - 1.2 * mh for ln in sec)):
        layout = "a_b" if not sec else "a_b_nested"
    if layout is None:                       # 退回：按 y 再右到左
        allb = big + small
        for i, b in enumerate(sorted(allb, key=lambda b: (b["y0"], -_cx(b))), 1):
            cells.append(cell(b, i, None, "char"))
        return cells, "小字行数对不上 a／b 夹注形态，格号按 y 再右到左（不是读序），读序看图补"
    bigs = sorted(big + strays, key=lambda b: b["y0"])
    for i, b in enumerate(bigs, 1):
        cells.append(cell(b, i, None, "char"))
    n = len(bigs)
    a, b2 = prim
    for j, q in enumerate(a, 1):
        cells.append(cell(q, n + j, "a", "jiazhu_a"))
    for j, q in enumerate(b2, 1):
        cells.append(cell(q, n + j, "b", "jiazhu_b"))
    if sec:
        ba, bb = sec                             # 右行 ba、左行 bb
        start = n + 1 + sum(1 for q in b2 if q["y1"] <= min(ba[0]["y0"], bb[0]["y0"]) + 0.3 * mh)
        for j, q in enumerate(ba):
            cells.append(cell(q, start + j, "ba", "jiazhu_a"))
        for j, q in enumerate(bb):
            cells.append(cell(q, start + j, "bb", "jiazhu_b"))
    return cells, layout


def build(book: str, page: int, col: int = 1, store=None):
    """返回 (Draft, 说明列表)。不写盘。"""
    import cv2
    from .._cv import ColumnMapper, ProductStore, load_book, page_key, special_page_mod as sp
    from .._cv import steps as _s  # noqa: F401
    from ..colview import merged_windows
    from ..seg_pin import Draft, PinError
    st = store or ProductStore()
    gray = cv2.imread(str(load_book(book).raw_path(page)), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise PinError(f"{book} p{page} 读不到原图")
    if not hasattr(sp, "title_leaf_boxes"):
        raise PinError("cv 版本不够：本 cv 的 special_page 没有书名叶逐字框（title_leaf_boxes，cv v0.12.33 起），先升 cv")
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
    page_cells, layout = assign_slots(boxes)
    cells = []
    for c in page_cells:
        p0 = [c["x0"], c["y0"], 1.0] @ M
        p1 = [c["x1"], c["y1"], 1.0] @ M
        cells.append({"slot": c["slot"], "sub": c["sub"], "kind": c["kind"],
                      "x0": round(float(min(p0[0], p1[0])), 1), "x1": round(float(max(p0[0], p1[0])), 1),
                      "y0": round(float(min(p0[1], p1[1])), 1), "y1": round(float(max(p0[1], p1[1])), 1)})
    notes.append(f"版式 {layout}；{sum(b['kind'] == 'big' for b in boxes)} 个大字＋{sum(b['kind'] == 'small' for b in boxes)} 个小字块")
    cx = (min(c["x0"] for c in cells), max(c["x1"] for c in cells))
    return Draft(book, page, col, cells, cx, "title_leaf_boxes", [c["slot"] for c in cells]), notes
