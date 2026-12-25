# -*- coding: utf-8 -*-
"""把 `guji audit cands` 算出的 `cands/1` 并进待审条目 doc（只追加新 ver，不动别的字段、不动别的条目）。

流程：`guji audit cands <册>`（出 `<册>.cards.cands.json`）→ `guji pending cands <册> --cards <该文件>`（本模块）→ `guji db sync`
→ 网站经 Worker `pending-doc` 读到 `doc.cands`（Worker 原样透传 raw.doc）。

配对：条目格号（`页:列:格[a|b]`，可变）对卡片 id 去册前缀后的格号；两边都有 `u` 且不同时不配（格号漂移，宁缺勿错）。
幂等：条目 doc 里已有同样的 cands（v／by／top／list 全同）不再追加；算法版本 `by` 变了或名次变了才追加新 ver。
只处理 open 条目（resolved／withdrawn／closed 不动）。
"""
from __future__ import annotations

import json

from .pending_items import ItemStore, norm_cell

OP = "cands"
WHY = "补候选字 cands/1（CV3）"


def _same(a: dict | None, b: dict | None) -> bool:
    key = lambda x: json.dumps({k: (x or {}).get(k) for k in ("v", "by", "top", "list", "p_other", "p_map", "why")},
                               ensure_ascii=False, sort_keys=True)
    return a is not None and b is not None and key(a) == key(b)


def merge_cands(store: ItemStore, cards: list[dict], *, by: str, why: str = WHY,
                stamps: dict[str, str] | None = None, us_now: dict[str, int] | None = None,
                fresh: set[str] | None = None) -> dict:
    """返回计数字典：{追加, 已有, 无卡, 无候选, 记原因, u 不符, open}。调用方负责 `store.save()`。

    `fresh`（GM2 12-25）：刚由 `pending add` 开出、页状态戳是同一刻 `_frame_added` 打上的条目 id——候选和戳同源，不清戳
    （原先会多写一行 op=stamp、doc 里 cands 原样重复，还把新卡的 page_sha 清成 None；SJ 史記 34 册 pi_91c009705462）。
    `stamps`／`us_now`（2026-12-22，page_sha）：{格号: 这次现算候选那一刻的页状态戳}、{格号: 现行账里这一格的 u}。给了才动戳：
    条目**已经有** `page_sha`（旧卡不补戳）、且新戳不同时，只在条目有 u 且＝现行账里这格的 u（确认还是同一格）才把条目顶层
    `page_sha` 换成新戳（戳要和读者看到的图一致）；确认不了的不刷，格号进返回的 `戳未刷`（列表）；但本轮给这格追加了候选（候选已按新状态现算）而新戳给不出／对不上同一格时，
    旧戳配新候选不对，把条目 `page_sha` 清成 None，格号进 `戳已清`（GM2 12-22；不给 stamps 的老调用只有「追加了候选」才会清）。"""
    by_cell: dict[str, dict] = {}
    for c in cards:
        cid = str(c.get("id") or "")
        if cid:
            by_cell[norm_cell(cid)] = c
    n = {"open": 0, "追加": 0, "已有": 0, "无卡": 0, "无候选": 0, "记原因": 0, "u 不符": 0}
    touched: set[str] = set()                   # 本轮改了候选的条目 id
    for r in store.by_state("open"):
        n["open"] += 1
        c = by_cell.get(norm_cell(r["cell"]))
        if c is None:
            n["无卡"] += 1
            continue
        cu, iu = c.get("u"), r.get("u")
        if cu is not None and iu is not None and int(cu) != int(iu):
            n["u 不符"] += 1
            continue
        cands = c.get("cands")
        if cands and not cands.get("list") and cands.get("why"):
            # 现算过但表是空的：只记原因（none／no_patch），doc.cands＝{list: [], why}；有真候选的老表不被它盖掉
            old = (r.get("doc") or {}).get("cands")
            if old and old.get("list"):
                n["已有"] += 1
            elif _same(old, cands):
                n["已有"] += 1
            else:
                store.set_fields(r["id"], {"cands": cands}, by=by, why=why, op=OP)
                touched.add(r["id"])
                n["记原因"] += 1
            continue
        if not cands or not cands.get("list"):
            n["无候选"] += 1
            continue
        if _same((r.get("doc") or {}).get("cands"), cands):
            n["已有"] += 1
            continue
        store.set_fields(r["id"], {"cands": cands}, by=by, why=why, op=OP)
        touched.add(r["id"])
        n["追加"] += 1
    if stamps is not None or touched:
        n["戳刷新"] = 0
        n["戳未刷"] = []
        n["戳已清"] = []
        for r0 in list(store.by_state("open")):
            r = store.items[r0["id"]]               # 取最新版（上面追加候选后 ver 已变）
            if not r.get("page_sha"):
                continue                            # 旧卡不补戳
            cell = norm_cell(r["cell"])
            new = (stamps or {}).get(cell) or (stamps or {}).get(r["cell"])
            if new == r["page_sha"]:
                continue
            u_now = (us_now or {}).get(cell, (us_now or {}).get(r["cell"]))
            same_cell = r.get("u") is not None and u_now is not None and int(r["u"]) == int(u_now)
            if new and same_cell:
                store.put(r, op="stamp", by=by, why="页状态戳换成这次出卡的（同一格，u 对得上）", page_sha=new)
                n["戳刷新"] += 1
            elif r["id"] in touched and r["id"] not in (fresh or ()):
                # 候选已按这次的状态现算追加了，戳却给不出新的／确认不了是同一格：旧戳配新候选，清掉
                store.put(r, op="stamp", by=by, why="候选已重算但给不出新戳或对不上同一格：清掉旧页状态戳", page_sha=None)
                n["戳已清"].append(r["cell"])
            elif new:
                n["戳未刷"].append(r["cell"])
    return n
