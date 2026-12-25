"""`guji glyph-db ncc-check`：重切后字形库例图错位自查（只读，GM2 12-06，Book 转 sheldon）。

刻例图是入库那一刻按当时切分裁的；重切、按新格号重绑人裁后标签跟着新格号走，图却可能还是旧切分那一格
（史記 g28–g30：标「澤」的库图其实是「又」；一个错例能带偏同册一大片 glyph_match）。本命令把库例图与**现行包同格**
的字块（`cell_shrink.patch_key` → `char_patch`，同 text-check 的取图口径）算 NCC，< 门槛（缺省 NCC_THR，0.8）的列清单。

口径（guji-agent 经验收件箱 2026-12-05 史記已验）：二值（>0 为墨）→ 裁到墨框 → 补成方形 → 缩 48px → 高斯模糊 → NCC。
库图是入库口径的 canonical 图，现格图先 `binarize_page`（edge_margin=0）再 `to_canonical`，与 `lib_text_check.drift_iou` 同。

**不改库、不进指纹、不写事件**；取不到现格图（缺原图/缓存/格已不存在）记 ``no_cell``，库图读不出记 ``no_lib``，两者不算错位。
跟 text-check 的 key_drift（墨点 IoU < 0.25，有文本分类前置）不同：这里不看文本，所有本册刻例都比；
需要时 ``--human-only`` 只比人裁来路，``--sample N`` 固定种子抽样（定期抽查，不必全量）。
借来的例（borrowed 表）不是本册格，不比。输出 tsv：key、字、来路、入库时刻、ncc、reason（``low``／``no_cell``／``no_lib``）。
"""
from __future__ import annotations

from ..feedback.levels import is_human_prov

import csv
import random
from contextlib import closing
import sqlite3
from collections import Counter
from pathlib import Path

NCC_THR = 0.8   # 12-06 由 0.9 收紧（CV3 校准：0.9 报了 75% 负例；0.8 召回 66%/误报 38%）
SIZE = 48
SIGMA = 1.0
COLS = ["key", "char", "provenance", "admitted_at", "via", "ncc", "reason"]


def _gauss_kernel(sigma: float):
    import numpy as np
    r = max(1, int(round(sigma * 3)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    return k / k.sum()


def _blur(a, sigma: float):
    import numpy as np
    k = _gauss_kernel(sigma)
    r = len(k) // 2
    p = np.pad(a, r, mode="edge")
    t = sum(k[i] * p[:, i:i + a.shape[1]] for i in range(len(k)))
    p = np.pad(t, ((r, r), (0, 0)), mode="edge")
    return sum(k[i] * p[i:i + a.shape[0], :] for i in range(len(k)))


def signature(img, size: int = SIZE, sigma: float = SIGMA):
    """灰度/二值图（>0 为墨）→ 裁墨框、补方、缩 `size`、模糊后的 float32 向量；没墨返回 None。"""
    import numpy as np
    a = np.asarray(img)
    if a.ndim == 3:
        a = a.mean(axis=2)
    ink = a > 0
    if not ink.any():
        return None
    ys, xs = np.where(ink)
    b = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    h, w = b.shape
    s = max(h, w)
    sq = np.zeros((s, s), np.float32)
    sq[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = b
    # 面积平均缩放（放大时退化成最近邻）；不依赖 cv2，测试可纯 numpy 跑
    idx = np.linspace(0, s, size + 1)
    lo, hi = np.floor(idx[:-1]).astype(int), np.maximum(np.ceil(idx[1:]).astype(int), np.floor(idx[:-1]).astype(int) + 1)
    cs = np.pad(sq.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    out = np.empty((size, size), np.float32)
    for i in range(size):
        for j in range(size):
            tot = cs[hi[i], hi[j]] - cs[lo[i], hi[j]] - cs[hi[i], lo[j]] + cs[lo[i], lo[j]]
            out[i, j] = tot / ((hi[i] - lo[i]) * (hi[j] - lo[j]))
    return _blur(out, sigma).ravel()


def ncc(a, b) -> float | None:
    """两张图的 NCC（零均值归一互相关）；任一边没墨或常数 → None。"""
    import numpy as np
    sa, sb = signature(a), signature(b)
    if sa is None or sb is None:
        return None
    sa, sb = sa - sa.mean(), sb - sb.mean()
    d = float(np.linalg.norm(sa) * np.linalg.norm(sb))
    return None if d < 1e-9 else round(float(sa @ sb) / d, 4)


def _lib_png_map(dbp, keys: dict[str, str]) -> dict[str, bytes | None]:
    """格键 → 库图 png（一次连接读完；`keys` 格键 → 实例号 iid）。"""
    out: dict[str, bytes | None] = {}
    with closing(sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)) as c:
        for k, iid in keys.items():
            r = c.execute("SELECT patch_png FROM instances WHERE instance_id=?", (iid,)).fetchone()
            out[k] = r[0] if r else None
    return out


def check_book(book: str, *, dbp, root, thr: float = NCC_THR, human_only: bool = False,
               sample: int | None = None, seed: int = 0, cell_img="auto", log=print) -> tuple[list[dict], Counter]:
    """一册自查 → (问题行, 统计)。`cell_img`：格记录 → 二值现格图｜None（测试可注入）。"""
    import cv2
    import numpy as np
    from .._cv import to_canonical
    from .lib_text_check import _cell_img_provider, _seed, lib_rows
    cells, _ = _seed(Path(root), book)
    lib = lib_rows(dbp, book)
    keys = sorted(lib)
    if human_only:
        keys = [k for k in keys if is_human_prov(lib[k]["provenance"])]
    if sample and len(keys) > sample:
        keys = sorted(random.Random(seed).sample(keys, sample))
    get = _cell_img_provider(Path(root), book) if cell_img == "auto" else cell_img
    pngs = _lib_png_map(dbp, {k: lib[k]["iid"] for k in keys})
    st: Counter = Counter()
    rows = []
    for k in keys:
        r = lib[k]
        row = {"key": k, "char": r["label"], "provenance": r["provenance"], "admitted_at": r["at"],
               "via": r["via"], "ncc": "", "reason": ""}
        a = None
        if pngs.get(k):
            a = cv2.imdecode(np.frombuffer(pngs[k], np.uint8), cv2.IMREAD_GRAYSCALE)
        cell = cells.get(k)
        x = None
        if cell is not None:
            try:
                x = get(cell)
            except Exception:      # noqa: BLE001 —— 一格取不到不拖垮整册
                x = None
        if a is None:
            row["reason"] = "no_lib"
        elif x is None:
            row["reason"] = "no_cell"
        else:
            v = ncc(a, to_canonical(x))
            if v is None:
                row["reason"] = "no_cell"
            else:
                row["ncc"] = v
                if v < thr:
                    row["reason"] = "low"
        st[row["reason"] or "ok"] += 1
        if row["reason"]:
            rows.append(row)
    log(f"  {book}：比 {len(keys)} 例，" + "，".join(f"{k} {v}" for k, v in st.most_common()))
    return rows, st


def write_tsv(rows: list[dict], path: str | Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def run(books: list[str], *, thr: float = NCC_THR, human_only: bool = False, sample: int | None = None,
        report: str | None = None, products=None, log=print) -> dict:
    from .._cv import glyph_db_path, products_root
    dbp, root = glyph_db_path(), (Path(products) if products else products_root())
    allrows, total = [], Counter()
    for b in books:
        rows, st = check_book(b, dbp=dbp, root=root, thr=thr, human_only=human_only, sample=sample, log=log)
        allrows += rows
        total.update(st)
    out = report or "glyph-ncc.tsv"
    write_tsv([r for r in allrows if r["reason"] == "low"] + [r for r in allrows if r["reason"] != "low"], out)
    log(f"错位嫌疑（ncc<{thr}）{sum(1 for r in allrows if r['reason'] == 'low')} 例 → {out}")
    return {"stat": dict(total), "low": sum(1 for r in allrows if r["reason"] == "low"), "report": out}
