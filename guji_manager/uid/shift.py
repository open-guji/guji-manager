"""拆页重拆后的页坐标平移（12-22 CV0／GM2）：旧账框按平移表挪到新图坐标再配 u。

平移表（TSV，首行表头；``#`` 开头的行忽略）两种写法都认：
- ``册\\t页\\tdx\\tdy``：页是账里的页号，新图坐标 = 旧坐标 + (dx, dy)；
- CV0 的 ``已换页表``／``已换页-全部-57半叶``：有 ``册 页(号) 旧crop 新crop`` 列（或现成的「左上平移dx,dy」列）（crop＝[左,上,右,下]），dx＝旧左−新左、dy＝旧上−新上；
  同页换过两次取第一次的旧、最后一次的新；有 ``书`` 列时可用 ``book_name`` 只取这本书的行。
不带平移表却整页框系统性平移（大批格 IoU 对不上、平移后对得上）时 ``suspect_shift`` 报出来，``advance`` 停下提示补表。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .match import IOU_MIN, Cell, iou


def load_shift_table(path: str | Path, vol: str, book_name: str | None = None) -> dict[int, tuple[float, float]]:
    out: dict[int, dict] = {}
    with open(path, encoding="utf-8") as f:
        rows = [r for r in csv.reader((ln for ln in f if ln.strip() and not ln.startswith("#")), delimiter="\t")]
    if not rows:
        return {}
    head = [h.strip() for h in rows[0]]
    for r in rows[1:]:
        d = dict(zip(head, r))
        if str(d.get("册", "")).strip() != str(vol):
            continue
        if book_name and "书" in d and d["书"] != book_name:
            continue
        p = int(d.get("页") or d.get("页号"))
        if "dx" in d and "dy" in d:
            out[p] = {"dx": float(d["dx"]), "dy": float(d["dy"])}
            continue
        col = next((k for k in d if k.startswith("左上平移dx,dy")), None)
        if col and d[col].strip():                 # CV0 已换页-全部-57半叶.tsv：现成的「dx,dy」列
            a, b = d[col].split(",")
            out[p] = {"dx": float(a), "dy": float(b)}
            continue
        oc, nc = json.loads(d["旧crop"]), json.loads(d["新crop"])
        if p in out and "old" in out[p]:
            out[p]["new"] = nc
        else:
            out[p] = {"old": oc, "new": nc}
    res: dict[int, tuple[float, float]] = {}
    for p, d in out.items():
        res[p] = (d["dx"], d["dy"]) if "dx" in d else (float(d["old"][0] - d["new"][0]), float(d["old"][1] - d["new"][1]))
    return res


def shifted(prev: list[Cell], dx: float, dy: float) -> list[Cell]:
    return [Cell(c.id, (c.box[0] + dx, c.box[1] + dy, c.box[2] + dx, c.box[3] + dy) if c.box else None, c.c, c.r) for c in prev]


def _matched_frac(prev: list[Cell], new: list[Cell]) -> float:
    pb = [c.box for c in prev if c.box]
    nb = [c.box for c in new if c.box]
    if not pb or not nb:
        return 0.0
    hit = 0
    for a in pb:
        if any(iou(a, b) >= IOU_MIN for b in nb):
            hit += 1
    return hit / len(pb)


def suspect_shift(prev: list[Cell], new: list[Cell], *, bin_px: int = 8, min_cells: int = 10) -> tuple[float, float] | None:
    """旧框与新框整页系统性平移时返回估计的 (dx, dy)，否则 None。

    条件：不平移时配得上的旧格 < 50%，而按直方图峰值（≥10 格、≥40% 的格同一平移量）平移后 ≥ 60%。"""
    pb = [c.box for c in prev if c.box]
    nb = [c.box for c in new if c.box]
    if len(pb) < min_cells or len(nb) < min_cells:
        return None
    if _matched_frac(prev, new) >= 0.5:
        return None
    import numpy as np
    pc = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in pb])
    nc = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in nb])
    d = (nc[None, :, :] - pc[:, None, :]).reshape(-1, 2)
    d = d[(np.abs(d[:, 0]) <= 1200) & (np.abs(d[:, 1]) <= 600)]
    if len(d) == 0:
        return None
    bins = np.round(d / bin_px).astype(int)
    keys, counts = np.unique(bins, axis=0, return_counts=True)
    cnt = {(int(k[0]), int(k[1])): int(c) for k, c in zip(keys, counts)}
    best, best_s = None, 0
    for (bx, by) in cnt:
        if abs(bx) <= 2 and abs(by) <= 2:
            continue
        s = sum(cnt.get((bx + i, by + j), 0) for i in (-1, 0, 1) for j in (-1, 0, 1))
        if s > best_s:
            best, best_s = (bx, by), s
    if best is None or best_s < max(min_cells, 0.4 * min(len(pb), len(nb))):
        return None
    sel = d[(np.abs(np.round(d[:, 0] / bin_px) - best[0]) <= 1) & (np.abs(np.round(d[:, 1] / bin_px) - best[1]) <= 1)]
    dx, dy = float(np.median(sel[:, 0])), float(np.median(sel[:, 1]))
    if _matched_frac(shifted(prev, dx, dy), new) < 0.6:
        return None
    return round(dx, 1), round(dy, 1)
