#!/usr/bin/env python3
"""``guji text cluster``：把 ``guji text crops`` 出的一批少见字头待审格，按**字图**重聚类并对库刻例，出「每簇一卡」的 char_card 清单。

做法出自 QTW 2026-12-21 全唐文 19 字头 79 格的重做（guji-agent 经验收件箱「机器整类认错的少见字头待审格」，用户 12-21 认可、
要求这类格一律走此流程）：机器把整类认成同一个字时，按机器首选字头成卡会整类都错；改按字图聚类，每簇的建议字取
「簇心对库刻例的最大余弦」，不取机器首选。

用法：
    guji text cluster <crops 的 items.tsv> -o 输出目录 --db <glyph.db> [--thr 0.10] [--margin 0.02] [--per-card 3]
        [--by-head [--group-col 机器首选]]

输入：``guji text crops`` 的 items.tsv（要有「净图」「裁图」两列；净图是只裁字框内的干净单字图，嵌向量用它，不带邻字）。
聚类：**缺省不分组、全部格一起**对 r5 向量做层次聚类（average、余弦，距离阈值 --thr 缺省 0.10），不看机器字——机器会整类认错，
  按机器字分组会把同一真字拆进不同组（QTW 79 格：不分组 23 簇，与 QTW 手工聚类逐簇一致；按机器首选分组 37 簇）；
  同字头里混着不同刻形的照样被拆开。要先按机器首选字分组再组内聚，加 --by-head。
对库刻例：候选字＝机器首选字头∪参校字（ref）∪簇心对全字表的前 --pool（缺省 15）名；每个候选字取库里该字的刻例（人标的排前、至多 --max-ex 个），
  算簇心对它们的最大余弦。**建议字**＝最大余弦最高的候选字；与第二名差 ≥ --margin（缺省 .02）且该字有人标刻例才标 high，
  否则 low（页上不预选，只给候选）。库里一个刻例都没有的候选字不参评；全无刻例时建议字取全字表首位，标 low、note「库无刻例」。

输出（-o 目录）：
  clusters.json   每簇：簇号、成员格号、机器首选分布、建议字、置信、候选表（字, 刻例数, 人标数, 最大余弦, 平均余弦）
  items.jsonl     给 `guji review-pages build char_card --need-click` 吃的格清单：{id, pre(簇的建议字), cluster, pre_conf, img, u, note, cands}
  clusters.tsv    一格一行：格号、簇号、建议字、置信、机器首选

出页（每簇一卡，没点不算答）：
    guji review-pages build char_card --items 输出目录/items.jsonl --book <册> --out 页.html --per-card 3 --need-click
    guji review-pages expand --cards 页.cards.json --results <后台导出> --out rows.jsonl     # 没点的卡不落库

需要：r5 权重与全字表向量包（guji model fetch／guji cache pull-rare-index）、glyph.db（guji db pull 得到的本书字形库）、numpy、scipy、Pillow。
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

HEAD_RE = None


def head_char(s: str) -> str:
    """「机器首选」列形如 `犮(0.93)`：取首字（缺则空）。"""
    s = (s or "").strip()
    return s[0] if s else ""


def cluster_vectors(E, groups: list[str], thr: float = 0.10) -> list[int]:
    """E：单位向量 (n, d)；groups：每行的分组键。组内 average/余弦 层次聚类，距离阈值 thr。返回全局簇号（从 1 起，按组顺序）。"""
    import numpy as np
    from scipy.cluster.hierarchy import fcluster, linkage
    n = len(groups)
    out = [0] * n
    nxt = 1
    by: dict[str, list[int]] = collections.OrderedDict()
    for i, g in enumerate(groups):
        by.setdefault(g, []).append(i)
    for g, ix in by.items():
        if len(ix) == 1:
            out[ix[0]] = nxt
            nxt += 1
            continue
        Z = linkage(np.asarray(E)[ix], "average", metric="cosine")
        lab = fcluster(Z, thr, "distance")
        remap: dict[int, int] = {}
        for i, l in zip(ix, lab):
            if int(l) not in remap:
                remap[int(l)] = nxt
                nxt += 1
            out[i] = remap[int(l)]
    return out


def centroid(E, ix: list[int]):
    import numpy as np
    c = np.asarray(E)[ix].mean(0)
    return c / (np.linalg.norm(c) + 1e-9)


def rank_lib(cen, lib: dict, margin: float = 0.02, fallback: str = "") -> dict:
    """簇心对库刻例。lib：{字: (V 单位向量 (k,d) 或 None, 人标数)}。返回
    {"pre", "conf", "note", "table": [(字, 刻例数, 人标数, 最大余弦, 平均余弦)…按最大余弦降序]}。"""
    rows = []
    for ch, (V, n_h) in lib.items():
        if V is None or len(V) == 0:
            continue
        s = V @ cen
        rows.append((ch, int(len(V)), int(n_h), round(float(s.max()), 4), round(float(s.mean()), 4)))
    rows.sort(key=lambda r: -r[3])
    if not rows:
        return {"pre": fallback, "conf": "low", "note": "库无刻例（候选字都没有库刻例）", "table": []}
    top = rows[0]
    gap = top[3] - (rows[1][3] if len(rows) > 1 else 0.0)
    ok = gap >= margin and top[2] >= 1
    note = f"库刻例最近 {top[0]}（n{top[1]}，人{top[2]}，max {top[3]}）" + (f"，领先次名 {gap:.3f}" if len(rows) > 1 else "")
    if not ok:
        note += "；" + ("领先不足" if gap < margin else "无人标刻例") + "，不预选"
    return {"pre": top[0], "conf": "high" if ok else "low", "note": note, "table": rows}


def lib_exemplars(conn, ch: str, embed, max_ex: int = 12):
    """glyph.db 里字 ch 的刻例向量（人标优先，至多 max_ex 个；不含字体／借库）。→ (V 或 None, 人标数)"""
    import io

    import numpy as np
    from PIL import Image
    rows = conn.execute("select patch_png, label_status from instances where label=? and patch_png is not null "
                        "order by (label_status='human') desc, instance_id limit ?", (ch, max_ex)).fetchall()
    vs, nh = [], 0
    for png, st in rows:
        try:
            vs.append(embed(np.array(Image.open(io.BytesIO(png)).convert("L"))))
            nh += st == "human"
        except Exception:  # noqa: BLE001 — 坏图跳过
            pass
    if not vs:
        return None, 0
    V = np.vstack(vs)
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    return V, nh


def run(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="guji text cluster", description="按字图重聚类＋对库刻例，出每簇一卡的 char_card 清单")
    ap.add_argument("items", help="guji text crops 的 items.tsv（要有「净图」「裁图」列）")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--db", required=True, help="本书 glyph.db（guji db pull 后在输出目录下）")
    ap.add_argument("--thr", type=float, default=0.10, help="聚类距离阈值（余弦，缺省 .10）")
    ap.add_argument("--margin", type=float, default=0.02, help="建议字领先次名的最小差（缺省 .02）")
    ap.add_argument("--max-ex", type=int, default=12, help="每个候选字最多取几个库刻例（人标优先，缺省 12）")
    ap.add_argument("--pool", type=int, default=15, help="候选字取簇心对全字表的前几名（缺省 15；真字常在 3c 前 15 之内但不在前 8）")
    ap.add_argument("--group-col", default="机器首选", help="分组列（取首字；缺省「机器首选」）")
    ap.add_argument("--by-head", action="store_true", help="先按分组列（缺省「机器首选」首字）分组再组内聚类；缺省不分组、全体一起聚（机器会整类认错，按机器字分组会把同一真字拆开）")
    ap.add_argument("--all-in-one", action="store_true", help="（兼容旧用法，现为缺省）不分组，全体一起聚")
    a = ap.parse_args(argv)

    import csv
    import sqlite3

    import numpy as np
    from PIL import Image

    tsv = Path(a.items)
    with open(tsv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    base = tsv.parent
    rows = [r for r in rows if r.get("净图") and (base / r["净图"]).is_file()]
    if not rows:
        raise SystemExit("✗ items.tsv 里没有「净图」可用的格（先 guji text crops；旧版 crops 没有净图列）")
    from ._cv import glyph_candidate_mod as GC, normalize_patch
    L = GC._load()

    def embed1(arr):
        return L["cnn"].embed([normalize_patch(arr)])[0]

    E = np.vstack([embed1(np.array(Image.open(base / r["净图"]).convert("L"))) for r in rows]).astype(np.float32)
    if E.shape[0] != len(rows):
        raise SystemExit("✗ 嵌出的向量行数不对：r5 权重不可用（先 guji model fetch）")
    E /= np.linalg.norm(E, axis=1, keepdims=True) + 1e-9
    groups = [head_char(r.get(a.group_col, "")) if a.by_head and not a.all_in_one else "*" for r in rows]
    lab = cluster_vectors(E, groups, a.thr)
    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    cache: dict = {}

    def ex(ch):
        if ch not in cache:
            cache[ch] = lib_exemplars(conn, ch, embed1, a.max_ex)
        return cache[ch]

    outd = Path(a.out)
    outd.mkdir(parents=True, exist_ok=True)
    members: dict[int, list[int]] = collections.OrderedDict()
    for i, l in enumerate(lab):
        members.setdefault(l, []).append(i)
    clusters, items = [], []
    for cl, ix in members.items():
        cen = centroid(E, ix)
        s = np.asarray(cen @ L["mat"].T)
        c50, _ = GC.rank_cell(s, L["chars"], L["index"], L["family"])
        pool = [c for c, _ in c50[:a.pool]]
        for i in ix:
            for c in (head_char(rows[i].get("机器首选", "")), (rows[i].get("ref") or "")[:1]):
                if c and c not in pool:
                    pool.append(c)
        res = rank_lib(cen, {c: ex(c) for c in pool}, a.margin, fallback=pool[0] if pool else "")
        heads = dict(collections.Counter(head_char(rows[i].get("机器首选", "")) for i in ix))
        clusters.append({"cluster": cl, "cells": [rows[i]["key"] for i in ix], "heads": heads, "pre": res["pre"],
                         "conf": res["conf"], "note": res["note"], "table": res["table"], "top_table": "".join(pool)})
        cands = [[r[0], f"库 max{r[3]} n{r[1]}人{r[2]}"] for r in res["table"][:6]]
        for c in pool[:10]:
            if c not in {x[0] for x in cands}:
                cands.append([c, "字表"])
        for i in ix:
            r = rows[i]
            items.append({"id": r["key"], "pre": res["pre"], "cluster": f"c{cl}", "pre_conf": res["conf"],
                          "img": str((base / r["裁图"]).resolve()), "u": int(r["u"]) if str(r.get("u", "")).isdigit() else None,
                          "note": f"簇 c{cl}（{len(ix)} 格）：{res['note']}；机器首选 {r.get('机器首选') or '无'}", "cands": cands})
    (outd / "clusters.json").write_text(json.dumps(clusters, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(outd / "items.jsonl", "w", encoding="utf-8") as fo:
        for it in items:
            fo.write(json.dumps({k: v for k, v in it.items() if v is not None}, ensure_ascii=False) + "\n")
    with open(outd / "clusters.tsv", "w", encoding="utf-8") as fo:
        fo.write("格号\t簇\t建议字\t置信\t机器首选\n")
        byid = {r["key"]: r for r in rows}
        for it in items:
            fo.write(f"{it['id']}\t{it['cluster']}\t{it['pre']}\t{it['pre_conf']}\t{byid[it['id']].get('机器首选', '')}\n")
    nh = sum(1 for c in clusters if c["conf"] == "high")
    print(f"{len(rows)} 格聚成 {len(clusters)} 簇（high {nh}，low {len(clusters) - nh}）→ {outd}/（items.jsonl 给 review-pages build char_card --need-click）")
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    sys.exit(main())
