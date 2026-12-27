"""切坏格检测（第一期：只读、只标，2026-11-04，史記第 8 轮计划第 3 项；A22、A31 评审过）。

离线工具，**不是 Step、不进任何 Step 的 code_deps**，不改放行。读一册若干页的 row_segment／cell_shrink／
seed_admit／align_ref 产物与字块缓存，把疑似切坏的格列成表，人看抽样后再定第二期的闸
（第二期在 seed_admit 写 `evidence.seg_kind`，why 码仍是 `seg_defect`，见 `review/reasons.py` 的 `SEG_KINDS`）。

四种 `seg_kind`（设计稿 ai-team domain/CV/质检/史記-r8-交A22/切坏检测判法设计稿-SJ.md）：

- `merged`  两字并一格（另有「超高无低谷」一路：墨高 ≥ `MERGED_TALL_H`＝1.8 倍格高、整字格，不要求低谷，两字笔画相碰连成一片时低谷判不出）：墨高 ≥ `MERGED_H` 倍基准（整字格按格高 `period`，夹注半格按本列夹注半格墨高中位），
  且竖向投影中段有低谷（墨 < `MERGED_VALLEY` 峰值、长 ≥ `MERGED_GAP` 格高），低谷上下两团各高 ≥ `MERGED_PART` 格高
  （防「三」「二」这种字中间本来就有空行），且两团墨量小比大 ≥ `MERGED_INK`（史記写本列尾字脚下的句读圈、残笔、污点
  只是一小团，A22 11-13 R011）。
- `clipped` 字被切掉一截：Step3 选中的切线穿墨（`cut_candidates` 里选中那条的 `seam_ink` ≥ `CLIP_SEAM_INK`），
  线两侧的格都标，有大印（`seals` 里的 stain）的页和打了 `seal_region` 旗的格不判（印泥满纸噪点）；
  或 cell_shrink 打了 `boundary_ink` 旗、且不是列尾格、本格没放行（列尾字脚贴版框就打旗；列首格留着）（A22：05:15:8:1a 字头被切到格外）。
  殿本 vol12 152 页（A22 11-04）：原口径 clipped 370 条几乎全是误报——boundary_ink 364 条多在列尾格，字脚贴版框
  就打旗；seam_ink 12–20 的 6 条有 4 条在卷首大印页。所以 boundary_ink 不单独算、阈值从 12 提到 30。
  **同字对照**（A22-4，11-05）：列端格（贴版框一格高以内的列首／列尾格）的墨高比同册同字列中格的墨高中位数矮
  （`< SAME_H`，或 `< SAME_H_WIDE` 且宽不跟着缩：宽比/高比 ≥ `SAME_ASPECT`），说明字缺了一截（多是剥框线连笔画
  一起剥掉、或切线落在字里）。参照只取已放行、离列首列尾各 2 格以外的格，同字 ≥ `SAME_MIN_REF` 个；
  扁字（参照墨高 < `SAME_FLAT` 格高，「一」）不判。只判列端：列中格同口径在殿本 vol12 标 18 格几乎全是好字
  （列中本来就有压扁的字），没有尺子量过。尺子＝殿本列端看图单两批（10 册 548 块，人点「切笔」41 块）：
  本判据加上后 clipped 中 26/41、误标 5 块（查准 0.84）；原来 seam_ink／boundary_ink 两条只中 1 块。
  殿本 vol12 全册仍是 0 条（列端没有缺一截的字）。
  **带框一侧**（B1③，11-05；11-05 晚提查全）：列端格墨高不比同字矮（`≥ FRAME_MIN_H`），靠版框那头有三种框线样之一，
  归 `frame_residue`：① 端区碎线（`end_debris`：端区里和字身分开的细碎截，占宽 ≥ `FRAME_DEBRIS`）；② 隔开又伸出
  字身的横条（第一版判据）。墨宽比同字 ≥ `FRAME_HEAVY_W` 的记「程度＝重」（整条框线横在字头字脚，影响识别），
  其余记「轻」（细微残笔，Sheldon 11-05：清得掉最好、清不掉也不太影响使用）；清框、不进字库只管「重」。
  殿本尺子（open-guji-dataset frame-end-crop，开关前后两版字块 677 块：带框 86、干净 526、切笔 65）：第一版只有 ③，
  中 27/86、误标 5；三样合起来中 52/86（查全 0.60）、误标 14（查准 0.79，误标里有几块看图确有残线）。漏的多是
  残线很短、贴在字脚里。只看墨高分不开（带框挂的线多只几像素高）。
  殿本 10 册看图单（11-05，按当时三样判据随机抽 150 块）：带框 69 块，查准 0.46；端区碎线 58/100、
  隔开横条 3/10、贴字细端条 8/40——细端条几乎全是字自己的横画或细微残笔，删掉。宽比 ≥ 1.20 的 40 块里带框 28
  （0.70），Sheldon 点名「严重、影响识别」的 4 格全在里面。
- `bleed`   邻格笔画溢入：cell_shrink 的 `edge_blob` 旗（上下带里与主体隔开的一块墨，`extractor._shape_features`）。
  A22 建议改用 `partition_strip` 的归属图，第一期先用现成旗，抽样不准再换。
- `frame_residue` 框线残笔：列首／列尾格（贴着版框一格高以内）的最终字块上，按全页半格线位
  （`CellShrinkStep._page_frame_lines` 同一算法，夹注半格线位）用 `extractor.inner_frame_band_mask` 还认得出线的
  （与 cell_shrink 剥线同一个定义；剥过还在＝没剥干净）。夹注 a/b 各自一块图块，各判。

用法：`python -m guji_manager.review.seg_defect <册> --pages 2,10 -w <工作区> [--out x.tsv]`；不给 --pages 跑整册。

**出单自检（B1③，A20／A31 11-05 定）**：`--gate` 只出同字对照命中的两类（`clipped`、`frame_residue`，特征以「同字」起头），
就是出单时要把已放行格改送人审的那批；`book_flags()` 是它的整册入口，`republish prep` 先跑它出
`<工作区>/reports/<册>/_publish/<rev>/seg_selfcheck.tsv`（旁边 `.meta.json` 记 manager 版本、参数、读过的各页
seed_admit／cell_shrink 产物指纹），`tools/zhengli/pending_list.py --seg-flags` 读。哪些书开、书级阈值在
`SELFCHECK_BOOKS`（按 book-text 条目 id），不写册配置。不在任何 Step 的 code_deps 里，不动产物指纹。
"""
from __future__ import annotations
from ..products_io import DECIDE_NEW, DECIDE_OLD
from ..products_io import read_decide

import argparse
import csv
import re
import statistics
import sys
from pathlib import Path

import numpy as np

SEG_KINDS = ("merged", "clipped", "bleed", "frame_residue")

MERGED_H = 1.6
MERGED_VALLEY = 0.10
MERGED_GAP = 0.08
MERGED_PART = 0.30
MERGED_TALL_H = 1.8  # 超高无低谷：墨高 ≥ 它×基准、竖向投影找不到低谷（两字笔画相碰连成一片，殿本 vol14 32:7:14「書」＋「曰」叠成 1.94 格高），单字不会这么高，照样标 merged（11-15，用户点名）
MERGED_INK = 0.20    # 低谷上下两团墨量的小比大 ≥ 它才算两个字：写本字脚下的句读圈、邻格残笔、污点只是一小团（史記 R011，A22 11-13）
CLIP_SEAM_INK = 30   # 殿本 vol12：12–20 全误报（A22 11-04）
SAME_H = 0.80        # 同字对照：墨高比低于它就算缺一截
SAME_H_WIDE = 0.85   # 墨高比在 SAME_H～它之间时，还要宽不跟着缩
SAME_ASPECT = 1.30   # 宽比/墨高比 ≥ 它＝只矮不窄（整字压扁的宽也跟着缩）
SAME_MIN_REF = 5     # 同字参照至少几个
SAME_FLAT = 0.30     # 参照墨高 < 它×格高的扁字（「一」）不判：墨高只有几像素，比值不稳
INK_THR = 160        # 墨像素：灰度 < 它
EDGE_ROWS = 2        # 列端边线压墨：字块框边线上下各几行（[边-2, 边+3)）

SAME_FRAME_W = 1.10  # 带框：墨宽比同字宽到它（框线伸出字身）
SAME_FRAME_H = 1.00  # 带框：墨高不比同字矮
END_BAND = 3         # 带框：靠版框那头最外几行算「端条」
FRAME_GAP = 0.30     # 端条往字身方向 8 行内最淡一行的墨 ≤ 它×端条最浓一行＝和字身隔开
FRAME_OVER = 0.05    # 端条墨列伸出字身左右的占比 ≥ 它
FRAME_MIN_H = 0.90   # 带框三种样都要墨高不比同字矮这么多（更矮的是切笔，归 clipped）
FRAME_DEBRIS = 0.15  # ① 端区碎线占字块宽 ≥ 它
FRAME_DEBRIS_H = 0.08  # ① 碎截高 ≤ max(3, 它×墨高)（再高像字自己的横画：「三」「旦」的末横也是独立一块）
FRAME_HEAVY_W = 1.20  # 带框记「重」：墨宽比同字 ≥ 它（看图单 11-05：40 块里 28 带框，严重 4 格全中）
SAME_PREFIX = "同字"  # 同字对照命中的特征都以它起头（--gate 只出这些）

#: 出单自检开不开、书级阈值，按 book-text 条目 id（工作区目录名 `<id>-<书名>` 的 id 段）。第一期两部，缺省都不开，
#: A31 按轮次开（cv doc/开关登记表.md 有登记）。clip_edge_ink：同字矮一截还要列端边线压墨 ≥ 它（史記 SJ 11-05 定 0.2）；
#: frame：开不开偏高／墨宽一侧（只在殿本尺子上量过）；review_kinds：哪几类把已放行格改送人审，其余只记旗
#: （已在单上的格照样带 seg_kind 当证据）。带框格 OCR 多半读对、机器放行格本不进字形库，送审只加活、人确认后
#: 带框字块反倒进库，所以缺省只送 clipped（第二期 glyphdb_admit 读旗表、有旗的人裁格不进库，再议送不送带框）。
SELFCHECK_BOOKS: dict[str, dict] = {
    "96mid1ogzk": {"enabled": False, "clip_edge_ink": 0.0, "frame": True,      # 欽定四庫全書總目（殿本）
                   "review_kinds": ["clipped"]},
    "988g3f0wsu": {"enabled": False, "clip_edge_ink": 0.2, "frame": False,     # 史記（文淵閣本）
                   "review_kinds": ["clipped"]},
}
#: 新增的书不再把书 id 写进代码（test_no_new_book_id_constants）：登记在 config/seg_selfcheck_books.json
#: （康熙字典 988mhdsvsz 武英殿本：frame 开，行为同原来写在这里的那一条）。
try:
    import json as _json
    from pathlib import Path as _Path
    for _bid, _cfg in _json.loads((_Path(__file__).resolve().parent.parent / "config" / "seg_selfcheck_books.json").read_text(encoding="utf-8")).items():
        if not _bid.startswith("_"):
            SELFCHECK_BOOKS.setdefault(_bid, _cfg)
except (OSError, ValueError):
    pass
#: 文淵閣本其余写本册同用史記口径（Agent 12-15：不登记时 seg check 退回殿本口径，写本长笔伸出格全报成 CLIP；
#: 史記 r58 台账 R012 同一坑，15 册殿本口径 clipped 54 列、史記口径 2 列）。只补 seg check 的书级阈值，
#: enabled 仍 False（出单自检不开），frame 关＝带框判据不开，与「认不出书就不开」一致。
for _bid in ("988g89tszv",   # 漢書
             "988g25ri0x",   # 後漢書
             "988g44mdch",   # 三國志
             "988g0zxp8q",   # 元史
             "988g08gtg1",   # 遼史
             "988g2xjmdl",   # 新唐書
             "988g37ugas",   # 南史
             "988g847j7k",   # 金史
             "988g4wehor",   # 舊唐書
             "988g7bsxsc"):  # 舊五代史
    SELFCHECK_BOOKS.setdefault(_bid, {"enabled": False, "clip_edge_ink": 0.2, "frame": False, "review_kinds": ["clipped"]})

FIELDS = ("格号", "seg_kind", "特征", "放行", "通道", "机器字", "整理本字", "字块键", "程度")


def _valley_split(patch: np.ndarray, cell_h: float) -> str | None:
    """竖向投影中段的低谷：返回特征说明，没有就 None。"""
    if patch is None or patch.size == 0:
        return None
    ink = (patch < 128).sum(axis=1).astype(float)
    if ink.max() <= 0:
        return None
    nz = np.nonzero(ink)[0]
    top, bot = int(nz[0]), int(nz[-1])
    low = ink < MERGED_VALLEY * ink.max()
    best = None
    y = top
    while y <= bot:
        if low[y]:
            y0 = y
            while y <= bot and low[y]:
                y += 1
            if y0 > top and y <= bot and (y - y0) >= MERGED_GAP * cell_h \
                    and (y0 - top) >= MERGED_PART * cell_h and (bot - y + 1) >= MERGED_PART * cell_h:
                up, down = ink[top:y0].sum(), ink[y:bot + 1].sum()
                if min(up, down) >= MERGED_INK * max(up, down):
                    best = (y0, y)
        y += 1
    return None if best is None else f"valley={best[0]}-{best[1]}"


def _ink_h(patch: np.ndarray | None) -> int | None:
    """字块墨高：墨像素（< INK_THR）≥ 2 个的行，首末行之间的高。"""
    if patch is None or patch.size == 0:
        return None
    rows = np.nonzero((patch < INK_THR).sum(axis=1) >= 2)[0]
    return None if rows.size == 0 else int(rows[-1] - rows[0] + 1)


def edge_line_ink(col_img: np.ndarray | None, bbox_col, bottom: bool) -> float:
    """列端边线压墨（SJ 11-05 量法，ai-team 史記-r8-交A22/史記边线压墨量法-SJ.py）：在列图上，取本格
    cell_shrink 字块框 `bbox_col`（不是 row_segment 格框：格框下沿常压着版框或邻字）靠版框那条边
    （列首格上沿 y0、列尾格下沿 y1-1），上下 [边-2, 边+3) 共 5 行、框宽以内，灰度 < INK_THR 的像素占比。
    字被切掉一截时，截口就压在这条边上。"""
    if col_img is None or col_img.size == 0 or bbox_col is None:
        return 0.0
    x0, y0, x1, y1 = (int(v) for v in bbox_col)
    edge = y1 - 1 if bottom else y0
    band = col_img[max(0, edge - EDGE_ROWS): edge + EDGE_ROWS + 1, max(0, x0): x1]
    return 0.0 if band.size == 0 else float((band < INK_THR).mean())


def same_char_clip(h: int, w: int, ref: tuple[float, float, int] | None, period: float) -> str | None:
    """同字对照：字块墨高 h、宽 w 对参照（墨高中位、宽中位、个数），像缺了一截就返回特征说明。"""
    if ref is None or h is None or not period:
        return None
    rh_med, rw_med, n = ref[:3]
    if n < SAME_MIN_REF or rh_med < SAME_FLAT * period or rh_med <= 0 or rw_med <= 0:
        return None
    rh, rw = h / rh_med, w / rw_med
    if rh < SAME_H or (rh < SAME_H_WIDE and rw / rh >= SAME_ASPECT):
        return f"同字墨高 {rh:.2f} 宽 {rw:.2f}（参照 {n} 个）"
    return None


def _ink_w(patch: np.ndarray | None) -> int:
    """字块墨宽：有墨像素（< INK_THR）的列数。"""
    if patch is None or patch.size == 0:
        return 0
    return int(((patch < INK_THR).sum(axis=0) > 0).sum())


def end_band(patch: np.ndarray | None, bottom: bool) -> tuple[float, float] | None:
    """靠版框那头的端条：从最外一行有墨（≥2 像素）起 `END_BAND` 行。返回 (gap, overhang)：
    gap＝端条往字身方向 8 行内最淡一行的墨 ÷ 端条最浓一行的墨（小＝端条和字身隔开，或端条比字脚宽得多）；
    overhang＝端条的墨列落在字身左右范围以外的占比（字身＝端条往里 max(2, 0.05 墨高) 行起、到墨高一半）。"""
    if patch is None or patch.size == 0:
        return None
    m = patch < INK_THR
    if bottom:
        m = m[::-1]
    rows = np.nonzero(m.sum(axis=1) >= 2)[0]
    if rows.size == 0:
        return None
    r0, ih = int(rows[0]), int(rows[-1] - rows[0] + 1)
    band = m[r0:r0 + END_BAND]
    nxt = m[r0 + END_BAND:r0 + END_BAND + 8].sum(axis=1)
    gap = float(nxt.min() / max(1, band.sum(axis=1).max())) if nxt.size else 1.0
    bcols = band.any(axis=0)
    body = m[r0 + END_BAND + max(2, int(0.05 * ih)):r0 + ih // 2].any(axis=0)
    xs = np.nonzero(body)[0]
    if xs.size == 0 or not bcols.any():
        return gap, 0.0
    out = bcols.copy()
    out[xs[0]:xs[-1] + 1] = False
    return gap, float(out.sum() / bcols.sum())


def end_debris(patch: np.ndarray | None, bottom: bool) -> tuple[float, int]:
    """靠版框那头的端区碎线：端区＝最外一行有墨起 max(6, 0.15 墨高) 行；整块落在端区、高很小的
    连通块（不算最大那块＝字身；高的上限见 FRAME_DEBRIS_H）是框线磨断后剩下的碎截。返回 (碎截占的列数 ÷ 字块宽, 碎截个数)。"""
    if patch is None or patch.size == 0:
        return 0.0, 0
    import cv2
    m = (patch < INK_THR).astype(np.uint8)
    if bottom:
        m = np.ascontiguousarray(m[::-1])
    rows = np.nonzero(m.sum(axis=1) >= 2)[0]
    if rows.size == 0:
        return 0.0, 0
    r0, ih = int(rows[0]), int(rows[-1] - rows[0] + 1)
    e = max(6, int(0.15 * ih))
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 2:
        return 0.0, 0
    big = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    cols = np.zeros(m.shape[1], bool)
    k = 0
    for i in range(1, n):
        x, y, w, h = (int(v) for v in st[i, :4])
        if i != big and y + h <= r0 + e + 1 and h <= max(3, FRAME_DEBRIS_H * ih):
            cols[x:x + w] = True
            k += 1
    return float(cols.sum() / m.shape[1]), k


def same_char_frame(patch: np.ndarray | None, ref: tuple | None, period: float, bottom: bool) -> str | None:
    """同字对照带框一侧：列端字块不比同字矮（墨高比 ≥ `FRAME_MIN_H`，矮的归 clipped），靠版框那头有下面任一种框线样：
    ① 端区碎线（`end_debris` 占宽 ≥ `FRAME_DEBRIS`）；② 隔开又伸出字身的横条（墨宽比同字 ≥ `SAME_FRAME_W`、墨高比 ≥ `SAME_FRAME_H`、`end_band` gap ≤ `FRAME_GAP`、
    overhang ≥ `FRAME_OVER`）。特征以「同字墨高 … 宽 …」起头，`frame_grade` 从里面读宽比定轻重。"""
    if patch is None or ref is None or len(ref) < 4 or not period:
        return None
    rh_med, _, n, rw_ink = ref[:4]
    if n < SAME_MIN_REF or rh_med < SAME_FLAT * period or rh_med <= 0 or rw_ink <= 0:
        return None
    h = _ink_h(patch)
    if not h:
        return None
    rh, rw = h / rh_med, _ink_w(patch) / rw_ink
    if rh < FRAME_MIN_H:
        return None
    head = f"{SAME_PREFIX}墨高 {rh:.2f} 宽 {rw:.2f}（参照 {n} 个）"
    ds, k = end_debris(patch, bottom)
    if ds >= FRAME_DEBRIS:
        return f"{head}端区碎线 {k} 截占宽 {ds:.2f}"
    if rh >= SAME_FRAME_H and rw >= SAME_FRAME_W:
        eb = end_band(patch, bottom)
        if eb is not None and eb[0] <= FRAME_GAP and eb[1] >= FRAME_OVER:
            return f"{head}端条隔开 {eb[0]:.2f} 伸出 {eb[1]:.2f}"
    return None


#: 进库闸（`lib_frame_heavy`）：库里同字刻例至少几个才判（同 SAME_MIN_REF），最多取几个算参照
LIB_REF_MAX = 60
#: 进库闸的端区宽：字块端区跨度 ≥ 字身跨度×LIB_SPREAD_FLOOR，且 ≥ 同字同一头中位×LIB_SPREAD_REL。
#: 11-05 看图单 150 块（人判带框 69）上量：1.0／1.5 拦 38 块、其中带框 30（查准 0.79），Sheldon 点名的严重 4 格全拦；
#: 原出单「重」档（墨宽比 ≥1.20）同一批拦 34 块、带框 24（0.71）、严重 4 格也全中。1.2／1.2 只拦 30（23 带框）、严重漏 2。
LIB_SPREAD_FLOOR, LIB_SPREAD_REL = 1.0, 1.5


def end_spread(patch: np.ndarray | None, bottom: bool) -> tuple[float, float] | None:
    """靠版框那头的端区比字身宽多少（与尺度无关，库里的刻例是归一化图也能比）：
    端区＝最外一行有墨起 max(6, 0.15 墨高) 行；字身＝`end_band` 同一段（端条往里到墨高一半）。
    返回 (端区墨列跨度 ÷ 字身墨列跨度, `end_band` 的 gap)；量不出 None。"""
    if patch is None or patch.size == 0:
        return None
    m = patch < INK_THR
    if bottom:
        m = m[::-1]
    rows = np.nonzero(m.sum(axis=1) >= 2)[0]
    if rows.size == 0:
        return None
    r0, ih = int(rows[0]), int(rows[-1] - rows[0] + 1)
    e = max(6, int(0.15 * ih))
    zone = np.nonzero(m[r0:r0 + e].any(axis=0))[0]
    body = np.nonzero(m[r0 + END_BAND + max(2, int(0.05 * ih)):r0 + ih // 2].any(axis=0))[0]
    if zone.size == 0 or body.size < 2:
        return None
    eb = end_band(patch, bottom)
    return float((zone[-1] - zone[0] + 1) / (body[-1] - body[0] + 1)), (eb[0] if eb else 1.0)


def lib_frame_heavy(patch: np.ndarray | None, refs: list) -> str | None:
    """人裁进字形库前的带框闸（Sheldon 11-08：带框重的字块不进字库）。库里的刻例是归一化图、和字块尺度不同，
    所以不比绝对墨宽，比「端区比字身宽多少」（`end_spread`）：字块某一头端区跨度 ÷ 字身跨度 ≥ `LIB_SPREAD_FLOOR`，
    且 ≥ 库里同字（`refs`）同一头中位数的 `LIB_SPREAD_REL` 倍（「上」「三」末横本来就宽，同字比掉），
    且端条和字身隔开（gap ≤ `FRAME_GAP`）或端区有碎线（`end_debris` ≥ `FRAME_DEBRIS`）——就返回特征说明，否则 None。
    库里同字不到 `SAME_MIN_REF` 个不判、照收（本书仅此一例的字不能因带框缺样本）。"""
    if patch is None or patch.size == 0:
        return None
    for bottom in (False, True):
        sp = end_spread(patch, bottom)
        if sp is None or sp[0] < LIB_SPREAD_FLOOR:
            continue
        rs = [x[0] for x in (end_spread(r, bottom) for r in refs[:LIB_REF_MAX]) if x is not None]
        if len(rs) < SAME_MIN_REF:
            return None
        med = statistics.median(rs)
        if sp[0] < LIB_SPREAD_REL * med:
            continue
        ds, k = end_debris(patch, bottom)
        if sp[1] <= FRAME_GAP or ds >= FRAME_DEBRIS:
            return (f"{'列尾' if bottom else '列首'}端区宽 {sp[0]:.2f} 倍字身（同字 {med:.2f}，参照 {len(rs)} 个）"
                    + (f"端区碎线占宽 {ds:.2f}" if ds >= FRAME_DEBRIS else f"端条隔开 {sp[1]:.2f}"))
    return None


def frame_grade(feature: str) -> str:
    """同字带框特征的程度：墨宽比 ≥ `FRAME_HEAVY_W` 为「重」，否则「轻」；不是同字带框特征返回空串。"""
    m = re.match(rf"{SAME_PREFIX}墨高 [\d.]+ 宽 ([\d.]+)", feature or "")
    if not m or "端区碎线" not in feature and "端条隔开" not in feature:
        return ""
    return "重" if float(m.group(1)) >= FRAME_HEAVY_W else "轻"


def _body(cc_chars):
    return [r for r in cc_chars if r.patch_key and r.cell_type != "empty"]


def same_char_refs(book: str, pages, store, cache) -> dict:
    """同册同字参照：(字, 是否夹注) → (墨高中位, 宽中位, 个数, 墨宽中位)。只取已放行、离本列首末各 2 格以外的格。"""
    from .._cv import page_key, read_view, resolve_patch_key, steps  # noqa: F401  —— steps 注册产物种类
    acc: dict[tuple[str, bool], list[tuple[int, int]]] = {}
    for page in pages:
        pk = page_key(page)
        chars = read_view(store, book, "cell_shrink", pk, "char_index")
        adm = read_decide(store, book, pk)
        if chars is None or adm is None:
            continue
        arec = {r.id: r for c in adm.columns for r in c.chars}
        for cc in chars.columns:
            body = _body(cc.chars)
            if not body:
                continue
            lo, hi = min(r.slot for r in body), max(r.slot for r in body)
            for r in body:
                a = arec.get(r.id)
                if a is None or not a.admit or not a.char or not (lo + 2 <= r.slot <= hi - 2):
                    continue
                p = _patch(cache, book, resolve_patch_key(book, r.patch_key, store))
                h = _ink_h(p)
                if h:
                    acc.setdefault((a.char, bool(r.sub)), []).append((h, p.shape[1], _ink_w(p)))
    return {k: (statistics.median(x[0] for x in v), statistics.median(x[1] for x in v), len(v),
                statistics.median(x[2] for x in v))
            for k, v in acc.items()}


def _patch(cache, book: str, key: str | None):
    if not key:
        return None
    import cv2
    from .._cv import imread as cv_imread
    p = cache.path(book, "char_patch", key)
    if not p.exists():
        return None
    return cv_imread(str(p), cv2.IMREAD_GRAYSCALE)


class _LineCtx:
    """给 `CellShrinkStep._page_frame_lines` 用的最小上下文：只读列图、参数取 cell_shrink 缺省＋半格线位开。"""

    def __init__(self, cache, book: str, frame_line_max_off: float):
        from .._cv import CellShrinkParams
        self._cache, self._book = cache, book
        self._p = CellShrinkParams(frame_line_max_off=frame_line_max_off, jiazhu_strip_rules=True)

    def image(self, kind: str, key: str):
        import cv2
        from .._cv import imread as cv_imread
        try:
            return cv_imread(str(self._cache.path(self._book, kind, key)), cv2.IMREAD_GRAYSCALE)
        except FileNotFoundError:   # 与 cv2.imread 同口径：缺图给 None
            return None

    def params_for(self, _step):
        return self._p


def _frame_residue(patch, r, cc_cells, lines: dict) -> str | None:
    """列端格最终字块上还认得出的内框细线：返回特征说明，没有就 None。"""
    from .._cv import inner_frame_band_mask
    if patch is None or cc_cells is None:
        return None
    cell_h = float(cc_cells.period or 0)
    if cell_h <= 0:
        return None
    y0 = r.bbox_col[1]
    out = []
    for bottom, key, edge in ((False, "frame_half_lines_top", cc_cells.border_top),
                              (True, "frame_half_lines_bottom", cc_cells.border_bottom)):
        lys = (lines.get(key) or {}).get(cc_cells.col) or []
        if edge is None or not lys:
            continue
        near = (r.bbox_col[3] >= edge - cell_h) if bottom else (r.bbox_col[1] <= edge + cell_h)
        if not near:
            continue
        ly = tuple((float(v) - y0, float(th)) for v, th in lys)
        m = inner_frame_band_mask(np.ascontiguousarray(patch), cell_h, bottom, ly)
        if m is not None and m.any():
            out.append(("下" if bottom else "上") + f"线 {int(m.sum())}px")
    return " ".join(out) or None


def _at_frame_end(r, lo: int, hi: int, c_cells, cell_h: float) -> str | None:
    """列首格（本列第一个字格、贴上版框一格高以内）给 "top"，列尾格（最后一个、贴下版框一格高以内）给 "bottom"。"""
    if r.slot == lo and c_cells.border_top is not None and r.bbox_col[1] <= c_cells.border_top + cell_h:
        return "top"
    if r.slot == hi and c_cells.border_bottom is not None and r.bbox_col[3] >= c_cells.border_bottom - cell_h:
        return "bottom"
    return None


def scan_page(book: str, page: int, store, cache, frame_line_max_off: float = 0.35,
              refs: dict | None = None, min_edge_ink: float = 0.0, frame: bool = False, end_tag: bool = False) -> list[dict]:
    """一页的疑似切坏格。`refs` 是 `same_char_refs` 的同字参照；不给就不做同字对照。
    `min_edge_ink`：同字对照命中后还要列端边线压墨（`edge_line_ink`）≥ 它才标，书级参数，缺省 0＝不要求。
    史記 02/03/08（SJ 11-05）：写本字大小差异大，同字对照 117 格只约 14 格真切坏，真的边线压墨都 ≥ 0.2；
    殿本尺子上的量数见 PR #133，殿本不开。`frame`：同字对照也查偏高／墨宽一侧（带框，归 frame_residue）。"""
    from .._cv import steps  # noqa: F401  —— 注册产物种类
    from .._cv import page_key
    from .._cv import read_view, resolve_patch_key
    pk = page_key(page)
    cells = read_view(store, book, "row_segment", pk, "cells")
    chars = read_view(store, book, "cell_shrink", pk, "char_index")
    adm = read_decide(store, book, pk)
    from ..alt_cut import store_align_ref
    ref = store_align_ref(store, book, page)
    try:
        seals = store.read(book, "seal_detect", pk, "seals")
    except Exception:                          # noqa: BLE001
        seals = None
    stain_page = any(x.kind == "stain" for x in (seals.seals if seals else []))
    if chars is None:
        return []
    arec = {r.id: r for c in (adm.columns if adm else []) for r in c.chars}
    coord = {r.id: r.ref_char for r in (ref.coord if ref else [])}
    # Step3 切线穿墨：(列, 格号) → seam_ink
    seam: dict[tuple[int, int], int] = {}
    period: dict[int, float] = {}
    for cc in (cells.columns if cells else []):
        period[cc.col] = float(cc.period or 0) or 0.0
        for cut in (getattr(cc, "cut_candidates", None) or []):
            cut = cut if isinstance(cut, dict) else cut.model_dump()
            cands, i = cut.get("candidates") or [], cut.get("chosen") or 0
            if not cands or i >= len(cands):
                continue
            si = int(cands[i].get("seam_ink") or 0)
            if si >= CLIP_SEAM_INK:
                for s in (cut.get("slot_above"), cut.get("slot_below")):
                    if s is not None:
                        seam[(cc.col, int(s))] = max(seam.get((cc.col, int(s)), 0), si)
    lines: dict = {}
    if cells is not None:
        from .._cv import CellShrinkStep
        try:
            lines = CellShrinkStep._page_frame_lines(None, _LineCtx(cache, book, frame_line_max_off), page, cells)
        except Exception:                      # noqa: BLE001 —— 缺列图就不判这一类
            lines = {}
    by_col = {cc.col: cc for cc in (cells.columns if cells else [])}
    col_imgs: dict[int, np.ndarray | None] = {}

    def _edge_of(col: int, r, end: str) -> float:
        if col not in col_imgs:
            from .._cv import column_key
            col_imgs[col] = _LineCtx(cache, book, frame_line_max_off).image("column_image", column_key(page, col))
        return edge_line_ink(col_imgs[col], r.bbox_col, end == "bottom")
    out: list[dict] = []
    for cc in chars.columns:
        jz = [r.height for r in cc.chars if r.sub and r.patch_key and r.height]
        jz_med = statistics.median(jz) if jz else 0.0
        ph = period.get(cc.col) or 0.0
        body = _body(cc.chars)
        hi = max((r.slot for r in body), default=0)
        lo = min((r.slot for r in body), default=0)
        c_cells = by_col.get(cc.col)
        for r in cc.chars:
            if not r.patch_key or r.cell_type == "empty":
                continue
            hits: list[tuple[str, str]] = []
            base = jz_med if r.sub else ph
            if base and r.height >= MERGED_H * base and "big_head" not in r.flags:   # 字头大字并格（cv row_segment big_head）本来占 2 格高
                v = _valley_split(_patch(cache, book, resolve_patch_key(book, r.patch_key, store)), base)
                if v:
                    hits.append(("merged", f"h={r.height:.0f}/{base:.0f} {v}"))
                elif not r.sub and r.height >= MERGED_TALL_H * base:
                    hits.append(("merged", f"h={r.height:.0f}/{base:.0f} 超高无低谷"))
            a = arec.get(r.id)
            si = None if stain_page or "seal_region" in r.flags else seam.get((cc.col, r.slot))
            if si:
                hits.append(("clipped", f"seam_ink={si}"))
            elif "boundary_ink" in r.flags and r.slot < hi and not (a is not None and a.admit):
                hits.append(("clipped", "boundary_ink"))
            elif refs and a is not None and a.char and c_cells is not None and ph \
                    and (end := _at_frame_end(r, lo, hi, c_cells, ph)):
                p = _patch(cache, book, resolve_patch_key(book, r.patch_key, store))
                sc = same_char_clip(_ink_h(p), p.shape[1] if p is not None else 0,
                                    refs.get((a.char, bool(r.sub))), ph)
                ei = _edge_of(cc.col, r, end) if sc else 0.0
                if sc and ei >= min_edge_ink:
                    tag = f" 端{'末' if end == 'bottom' else '首'}" if end_tag else ""
                    hits.append(("clipped", f"{sc} 边线压墨 {ei:.2f}{tag}"))
            if frame and refs and a is not None and a.char and c_cells is not None and ph \
                    and (end := _at_frame_end(r, lo, hi, c_cells, ph)):
                sf = same_char_frame(_patch(cache, book, resolve_patch_key(book, r.patch_key, store)),
                                     refs.get((a.char, bool(r.sub))), ph, end == "bottom")
                if sf:
                    hits.append(("frame_residue", sf))
            if "edge_blob" in r.flags:
                hits.append(("bleed", "edge_blob"))
            if lines:
                fr = _frame_residue(_patch(cache, book, resolve_patch_key(book, r.patch_key, store)),
                                    r, by_col.get(cc.col), lines)
                if fr:
                    hits.append(("frame_residue", fr))
            for kind, feat in hits:
                out.append({"格号": r.id.split(":", 1)[1] if r.id.count(":") >= 4 else r.id,
                            "seg_kind": kind, "特征": feat,
                            "放行": "是" if a is not None and a.admit else "否",
                            "通道": (a.channel or "") if a is not None else "",
                            "机器字": (a.char or "") if a is not None else "",
                            "整理本字": coord.get(r.id) or "",
                            "字块键": r.patch_key,
                            "程度": frame_grade(feat) if kind == "frame_residue" else ""})
    return out


GATE_KINDS = ("clipped", "frame_residue")


def is_gate_row(row: dict) -> bool:
    """出单自检要送审的一条：同字对照命中的 clipped／frame_residue（其余几类还没在尺子上量过，只列不送）。"""
    return row["seg_kind"] in GATE_KINDS and str(row["特征"]).startswith(SAME_PREFIX)


def book_id_of(workspace) -> str:
    """书的条目 id：先认工作区 `workspace.yaml` 的 `id:`（2026-10-28 起＝book ID），没有再取目录名 `<id>-<书名>` 的 id 段
    （与 cv republish.text_id_of 同口径）。

    史記 r58/r59（A22 11-13，台账 R012）：任务机上的工作区目录名认不出 id 时，`SELFCHECK_BOOKS` 查不到史記，
    seg check 退回殿本口径（clip_edge_ink 0），写本长笔伸出格全报成 CLIP——15 册殿本口径 clipped 54 列、史記口径 2 列。"""
    from .pending_items import text_id_of_ws
    return text_id_of_ws(Path(workspace).resolve())


def book_opts(book_id: str) -> dict | None:
    """`SELFCHECK_BOOKS` 里这部书的设置；没登记＝None（不开）。"""
    o = SELFCHECK_BOOKS.get(book_id)
    return dict(o) if o else None


def _pages_of(store, book: str) -> list[int]:
    return sorted(int(p.stem[1:]) for p in store.step_dir(book, "cell_shrink").glob("p*.json"))


def book_flags(book: str, store, cache, opts: dict | None = None, *, pages=None, gate: bool = False,
               frame_line_max_off: float = 0.35) -> tuple[list[dict], dict]:
    """整册切坏检测（出单自检入口）：返回 (行, meta)。`opts` 取 `SELFCHECK_BOOKS` 的一项（clip_edge_ink、frame），
    `gate` 只留 `is_gate_row` 的。meta 记 manager 版本、参数、读过的各页 seed_admit／cell_shrink 产物指纹，
    读表的一方对不上就判过期重算。"""
    opts = dict(opts or {})
    all_pages = _pages_of(store, book)
    pages = all_pages if pages is None else list(pages)
    refs = None if opts.get("no_same_char") else same_char_refs(book, all_pages, store, cache)
    rows = [r for p in pages for r in scan_page(book, p, store, cache, frame_line_max_off, refs,
                                                    float(opts.get("clip_edge_ink") or 0.0), bool(opts.get("frame")),
                                                    bool(opts.get("clip_end_tag")))]
    if gate:
        rows = [r for r in rows if is_gate_row(r)]
    from .._cv import page_key
    try:
        from .. import __version__ as mv       # 不用 importlib.metadata：可编辑安装下是旧号
    except Exception:                          # noqa: BLE001
        mv = None
    meta = {"tool": "guji_manager.review.seg_defect", "manager_version": mv, "book": book, "gate": gate,
            "review_kinds": list(opts.get("review_kinds") or ["clipped"]),
            "params": {"clip_edge_ink": float(opts.get("clip_edge_ink") or 0.0), "frame": bool(opts.get("frame")),
                       "frame_line_max_off": frame_line_max_off,
                       "thresholds": {k: globals()[k] for k in (
                           "SAME_H", "SAME_H_WIDE", "SAME_ASPECT", "SAME_MIN_REF", "SAME_FLAT", "SAME_FRAME_W",
                           "SAME_FRAME_H", "END_BAND", "FRAME_GAP", "FRAME_OVER", "FRAME_MIN_H", "FRAME_DEBRIS",
                           "FRAME_DEBRIS_H", "FRAME_HEAVY_W", "INK_THR")}},
            "products": {step: {page_key(p): store.sha(book, step, page_key(p)) for p in all_pages}
                         for step in (DECIDE_OLD, DECIDE_NEW, "cell_shrink")},
            "n": len(rows), "by_kind": {k: sum(1 for r in rows if r["seg_kind"] == k) for k in SEG_KINDS},
            "frame_heavy": sum(1 for r in rows if r.get("程度") == "重")}
    return rows, meta


def meta_fresh(meta: dict, store, book: str) -> bool:
    """旗表的 meta 和现行产物指纹对得上吗（对不上＝过期，要重算）。"""
    from .._cv import page_key
    want = meta.get("products") or {}
    for step in (DECIDE_OLD, DECIDE_NEW, "cell_shrink"):
        have = {page_key(p): store.sha(book, step, page_key(p)) for p in _pages_of(store, book)}
        if have != want.get(step):
            return False
    return True


def write_table(rows: list[dict], meta: dict, out: Path) -> None:
    """写旗表 tsv＋同名 `.meta.json`。"""
    import json
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    out.with_name(out.name + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
                                                      encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("book")
    ap.add_argument("--pages", default="")
    ap.add_argument("-w", "--workspace", required=True)
    ap.add_argument("--products", default="", help="产物根，缺省 <工作区>/products（或 GUJI_PRODUCTS_DIR）")
    ap.add_argument("--out", default="", help="旗表路径；--gate 缺省 <工作区>/reports/<册>/seg_selfcheck.tsv，否则 stdout")
    ap.add_argument("--gate", action="store_true",
                    help="出单自检：只出同字对照命中的 clipped／frame_residue，书级参数取 SELFCHECK_BOOKS，写 tsv＋.meta.json")
    ap.add_argument("--force", action="store_true", help="--gate 时书没在 SELFCHECK_BOOKS 里开也照跑（试跑用）")
    ap.add_argument("--clip-edge-ink", type=float, default=None,
                    help="同字对照还要列端边线压墨 ≥ 它（书级；史記 0.2，殿本不用）；给了就盖过书级表")
    ap.add_argument("--frame", action="store_true", default=None, help="同字对照也查偏高／墨宽一侧（带框）")
    ap.add_argument("--no-same-char", action="store_true", help="不做同字对照（省读全册字块）")
    ap.add_argument("--frame-line-max-off", type=float, default=0.35, help="同册配置 cell_shrink.frame_line_max_off")
    a = ap.parse_args(argv)
    import os
    from .._cv import ImageCache
    from .._cv import ProductStore
    ws = Path(a.workspace)
    prod = Path(a.products or os.environ.get("GUJI_PRODUCTS_DIR") or ws / "products")
    store, cache = ProductStore(prod), ImageCache(ws / "cache")
    bid = book_id_of(ws)
    opts = book_opts(bid) or {}
    if a.gate and not opts.get("enabled") and not a.force:
        print(f"{a.book}: 书 {bid} 没在 SELFCHECK_BOOKS 里开出单自检，不出表（试跑加 --force）", file=sys.stderr)
        return 0
    if a.clip_edge_ink is not None:
        opts["clip_edge_ink"] = a.clip_edge_ink
    if a.frame:
        opts["frame"] = True
    if a.no_same_char:
        opts["no_same_char"] = True
    pages = [int(x) for x in a.pages.split(",") if x.strip()] if a.pages else None
    rows, meta = book_flags(a.book, store, cache, opts, pages=pages, gate=a.gate,
                            frame_line_max_off=a.frame_line_max_off)
    out = a.out or (str(ws / "reports" / a.book / "seg_selfcheck.tsv") if a.gate else "")
    if out:
        write_table(rows, meta, Path(out))
    else:
        w = csv.DictWriter(sys.stdout, fieldnames=FIELDS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print(f"{a.book}: {len(pages) if pages else len(_pages_of(store, a.book))} 页，{len(rows)} 条 {meta['by_kind']}"
          + (f" → {out}" if out else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
