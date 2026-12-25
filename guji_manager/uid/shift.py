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
    """读平移表 → {页: (dx, dy)}。**一页只许一行**：同页先后换过几次裁切框（如汉书 13:0482b）时，调用方要把平移量合成一行
    （最早那版旧框左边 − 最新那版新框左边），出现第二行就报错退出，不自动相加也不取最后一行（CV0 12-22）。"""
    out: dict[int, tuple[float, float]] = {}
    seen: dict[int, list] = {}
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
        col = next((k for k in d if k.startswith("左上平移dx,dy")), None)
        if "dx" in d and "dy" in d:
            v = (float(d["dx"]), float(d["dy"]))
            old_new = None
        elif col and d[col].strip():                 # CV0 已换页-全部-57半叶.tsv：现成的「dx,dy」列
            a, b = d[col].split(",")
            v = (float(a), float(b))
            old_new = None
        else:
            oc, nc = json.loads(d["旧crop"]), json.loads(d["新crop"])
            v = (float(oc[0] - nc[0]), float(oc[1] - nc[1]))
            old_new = (oc, nc)
        seen.setdefault(p, []).append((v, old_new))
    dup = {p: x for p, x in seen.items() if len(x) > 1}
    if dup:
        msg = []
        for p, x in sorted(dup.items()):
            hint = ""
            if all(o for _, o in x):                  # 有新旧 crop：给出合成值（最早旧左 − 最新新左），让人核过再写成一行
                oc0, nc1 = x[0][1][0], x[-1][1][1]
                hint = f"（合成：dx={oc0[0] - nc1[0]:g} dy={oc0[1] - nc1[1]:g}，请核过再合成一行）"
            msg.append(f"第 {p} 页 {len(x)} 行{hint}")
        raise SystemExit(f"✗ 平移表 {path} 里册 {vol} 有页出现多行：{'；'.join(msg)}。一页只许一行：同页多次换裁切框要合成 "
                         "（最早那版旧框左边 − 最新那版新框左边）一行再给，不自动相加、不取最后一行")
    for p, x in seen.items():
        out[p] = x[0][0]
    return out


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


SHIFT_GAIN = 0.15    # 不平移已配上 ≥50% 时，平移后要多配上这么多才算整页平移


def char_shift(prev: list[Cell], new: list[Cell]) -> tuple[float, float] | None:
    """按「同一个字挪到哪」估整页平移。挪动正好约一列宽时几何对得上邻列、看不出来，只有字能分辨。

    同字两格的位移投票取峰值；峰值平移超过半个字框、按它配上且字相同的格 ≥10、且是不平移时的两倍以上，才算。"""
    from collections import defaultdict
    by_c: dict = defaultdict(list)
    for c in new:
        if c.box and c.c:
            by_c[c.c].append(c.box)
    olds = [c for c in prev if c.box and c.c in by_c]
    if len(olds) < 10:
        return None
    w = sorted(c.box[2] - c.box[0] for c in olds)[len(olds) // 2]
    h = sorted(c.box[3] - c.box[1] for c in olds)[len(olds) // 2]
    votes: dict = defaultdict(list)
    for c in olds:
        for b in by_c[c.c]:
            dx, dy = b[0] - c.box[0], b[1] - c.box[1]
            votes[(round(2 * dx / w), round(2 * dy / h))].append((dx, dy))
    peak = max(votes.values(), key=len)
    dx = sorted(v[0] for v in peak)[len(peak) // 2]
    dy = sorted(v[1] for v in peak)[len(peak) // 2]
    if abs(dx) <= w / 2 and abs(dy) <= h / 2:
        return None

    def same(ox: float, oy: float) -> int:
        return sum(any(abs(b[0] - c.box[0] - ox) <= w / 4 and abs(b[1] - c.box[1] - oy) <= h / 4 for b in by_c[c.c])
                   for c in olds)

    at, zero = same(dx, dy), same(0, 0)
    return (dx, dy) if at >= 10 and at >= 2 * max(zero, 1) else None


def suspect_shift(prev: list[Cell], new: list[Cell], *, bin_px: int = 8, min_cells: int = 10) -> tuple[float, float] | None:
    """旧框与新框整页系统性平移时返回估计的 (dx, dy)，否则 None。

    按直方图峰值（≥10 格、≥40% 的格同一平移量）估平移，平移后配得上 ≥ 60%，且：不平移配得上 < 50%，
    或平移后比不平移多配上 ≥ ``SHIFT_GAIN``。后一条是 12-25 加的：页图左右挪约一列宽时，旧框正好压在邻列上，
    不平移也能配上 50–67%，只看「< 50%」会放过去，u 整列绑到邻格（后汉书换图页 18 页）。"""
    pb = [c.box for c in prev if c.box]
    nb = [c.box for c in new if c.box]
    if len(pb) < min_cells or len(nb) < min_cells:
        return None
    by_char = char_shift(prev, new)
    if by_char:
        return by_char
    f0 = _matched_frac(prev, new)
    if f0 > 1 - SHIFT_GAIN:            # 不平移已配上大半，平移再好也多不出 SHIFT_GAIN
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
    f1 = _matched_frac(shifted(prev, dx, dy), new)
    if f1 < 0.6 or (f0 >= 0.5 and f1 - f0 < SHIFT_GAIN):
        return None
    return round(dx, 1), round(dy, 1)


# ── 从两版页表直接算平移（12-23 CV0 建议：不用人工合成多行表）──────────────────────

def _ops_crop(row: dict, what: str) -> tuple[str, list[float]]:
    """页表行 → (来源图, crop 的左、上)；只认「只有 crop」的页：有缩放、旋转、其它变换就报错（不硬平移）。"""
    ops = row.get("ops") or []
    crops = [o for o in ops if isinstance(o, dict) and "crop" in o]
    other = [o for o in ops if not (isinstance(o, dict) and ("crop" in o and set(o) == {"crop"} or "crop" not in o and "manual" in o))]   # manual＝人工重裁的说明，不是变换
    if len(crops) != 1 or other:
        raise ValueError(f"{what}：页表 ops 不是单一 crop（{ops}），缩放／旋转／多步变换不能按平移处理")
    c = crops[0]["crop"]
    if len(c) != 4:
        raise ValueError(f"{what}：crop 不是 4 个数 {c}")
    return str(row.get("src")), [float(c[0]), float(c[1])]


def shift_from_tables(old: dict, new: dict, pages: set[int] | None = None) -> dict[int, tuple[float, float]]:
    """两版页表（``read_table`` 的结果）→ {页: (dx, dy)}：新图坐标 = 旧坐标 + (dx, dy)，dx = 旧 crop 左 − 新 crop 左。

    按页序（seq）对页；账里的页号取新表的 ``page``。来源图（src）变了、有缩放／旋转，或页图宽高比不再一致时报错；
    平移量为 0 的页不列。旧表里没有的页不列。"""
    oseq = {r["seq"]: r for r in old.get("pages") or [] if r.get("seq")}
    out: dict[int, tuple[float, float]] = {}
    for r in new.get("pages") or []:
        o = oseq.get(r.get("seq"))
        if o is None:
            continue
        pg = int(r["page"])
        if pages is not None and pg not in pages:
            continue
        if o.get("sha256") == r.get("sha256"):
            continue
        osrc, (ol, ot) = _ops_crop(o, f"旧页表 {r.get('seq')}")
        nsrc, (nl, nt) = _ops_crop(r, f"新页表 {r.get('seq')}")
        if osrc != nsrc:
            raise ValueError(f"{r.get('seq')}：来源图变了（{osrc} → {nsrc}），不是同一张图上的重裁，不能按平移处理")
        dx, dy = ol - nl, ot - nt
        if dx or dy:
            out[pg] = (dx, dy)
    return out


def shift_from_revs(book_id: str, vol: str, old_rev: int, new_rev: int | None = None, pages=None, src=None):
    """读 R2 上的两版页表算平移；new_rev 缺省取最新正式版。中间版不用管：crop 是绝对位置，旧版必须是**账对应的那一版**。"""
    from ..datastore import sources as S
    src = src or S._client()
    vol = S.norm_vol(str(vol))
    if new_rev is None:
        revs = S.revisions(src, book_id, vol)
        new_rev = revs[-1]
    old = S.read_table(src, book_id, vol, old_rev)
    new = S.read_table(src, book_id, vol, new_rev)
    return shift_from_tables(old, new, set(pages) if pages is not None else None), new_rev


def right_shift_from_tables(old: dict, new: dict, pages: set[int] | None = None) -> dict[int, tuple[float, float]]:
    """同 ``shift_from_tables``，但给「右上原点」坐标（事件锚 ``raw_page_px@top-right``）用：
    x 方向挪的是右缘 = (新左+新宽) − (旧左+旧宽)，y 方向 = 旧上 − 新上。crop 是 [左, 上, 宽, 高]。
    （CV0 三国志 14 册实测 26/3/0 的口径。）"""
    out: dict[int, tuple[float, float]] = {}
    oseq = {r["seq"]: r for r in old.get("pages") or [] if r.get("seq")}
    for r in new.get("pages") or []:
        o = oseq.get(r.get("seq"))
        if o is None or o.get("sha256") == r.get("sha256"):
            continue
        pg = int(r["page"])
        if pages is not None and pg not in pages:
            continue
        osrc, _ = _ops_crop(o, f"旧页表 {r.get('seq')}")
        nsrc, _ = _ops_crop(r, f"新页表 {r.get('seq')}")
        if osrc != nsrc:
            raise ValueError(f"{r.get('seq')}：来源图变了（{osrc} → {nsrc}），不能按平移处理")
        oc = next(x["crop"] for x in o["ops"] if "crop" in x)
        nc = next(x["crop"] for x in r["ops"] if "crop" in x)
        dxr, dy = (nc[0] + nc[2]) - (oc[0] + oc[2]), oc[1] - nc[1]
        if dxr or dy:
            out[pg] = (float(dxr), float(dy))
    return out


# ── 旧 rev 自动算（12-23 CV0：不靠人填；按页、按账行／裁决的时间对页表 rev 历史）──────────────

def _utc(ts: str | None):
    import datetime as dt
    if not ts:
        return None
    try:
        d = dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def rev_history(src, book_id: str, vol: str, extra_rev: int | None = None) -> list[tuple[int, str, dict]]:
    """[(rev, created, 页表)]，按 rev 升序。预发（status: staged）的不算「当时在用的版」，除非是调用方点名的 ``extra_rev``（要推的新版）。"""
    from ..datastore import sources as S
    vol = S.norm_vol(str(vol))
    out = []
    for r in S.revisions(src, book_id, vol):
        t = S.read_table(src, book_id, vol, r)
        if t.get("status") == "staged" and r != extra_rev:
            continue
        out.append((r, str(t.get("created") or ""), t))
    return out


def rev_at(hist: list[tuple[int, str, dict]], ts: str | None) -> int | None:
    """``ts`` 那一刻在用的页表 rev＝created 不晚于 ts 的最新一版；ts 早于所有版本取最早版；ts 读不出来回 None。"""
    t = _utc(ts)
    if t is None or not hist:
        return None
    pick = hist[0][0]
    for r, created, _ in hist:
        c = _utc(created)
        if c is not None and c <= t:
            pick = r
    return pick


def auto_shifts(hist, new_rev: int, page_ts: dict[int, str], *, right: bool = False, expect_old: int | None = None):
    """按页算平移：每页的旧 rev＝``rev_at(该页的账行／裁决时间)``，到 ``new_rev``。→ ({页: (dx, dy)}, {页: 旧rev})。
    ``expect_old``（人填的旧 rev，只用来核对）：有平移的页自动算出的旧 rev 与它不同 → ValueError，不算。"""
    tabs = {r: t for r, _, t in hist}
    if new_rev not in tabs:
        raise ValueError(f"页表里没有 r{new_rev:03d}")
    fn = right_shift_from_tables if right else shift_from_tables
    shifts, used, off = {}, {}, {}
    for pg, ts in sorted(page_ts.items()):
        o = rev_at(hist, ts)
        if o is None or o >= new_rev:
            continue
        d = fn(tabs[o], tabs[new_rev], {pg})
        if pg in d:
            shifts[pg], used[pg] = d[pg], o
            if expect_old is not None and o != expect_old:
                off[pg] = o
    if off:
        raise ValueError(f"人填的旧 rev r{expect_old:03d} 与按时间自动算出的对不上：" +
                         "；".join(f"第 {p} 页自动 r{o:03d}" for p, o in sorted(off.items())[:12]) + "。不算，核对账行／裁决时间和页表 created 后再跑")
    return shifts, used
