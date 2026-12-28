"""包里的「重影格」「空栏切成格」检查（GM2 12-25，三国志14 换后查出；只告警，不拦）。

读一册产物包的 char_decide，每页查两条：
  重影  同页某列里连续 ≥ ``MIN_RUN`` 个有字格的字串，原样出现在另一列（短列下方切出又认成字的邻列影子：126:1:12-21 与 126:2:12-21）；
  空栏  一页里整列都是空字格（char 为空）且这样的格合计 ≥ ``MIN_EMPTY``（标题页空栏线被切成一整页格：14 第 2 页 147 格、第 54 页 162 格）。
``python3 -m guji_manager.ops.ghost_cells --products <包根> --vol 14 [--pages 126,134]``；换包收尾可调用 ``scan(products, vol)``。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MIN_RUN = 6
MIN_EMPTY = 30
_BLANK = ("", "□", "〓")


def _pages(products, vol):
    from ..products_io import decide_pages
    for f in decide_pages(products, vol):      # 新旧目录名都认（GUJI-903）
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cols: dict[int, list[tuple[int, str, str]]] = {}
        for c in (__import__("guji_manager.products_io", fromlist=["layer"]).layer(raw) or {}).get("columns") or []:
            for ch in c.get("chars") or []:
                p = str(ch.get("id") or "").split(":")
                if len(p) >= 4 and p[2].lstrip("-").isdigit():
                    s = "".join(x for x in p[3] if x.isdigit())
                    cols.setdefault(int(p[2]), []).append((int(s) if s else 0, str(ch.get("id")), ch.get("char") or ""))
        yield int(f.stem[1:]), cols


def scan_page(cols: dict) -> dict:
    ghosts, empty = [], 0
    for ci, cells in cols.items():
        cells.sort()
        if cells and all(c[2] in _BLANK for c in cells) and len(cells) >= 8:
            empty += len(cells)
        # 连续有字段
        runs, cur = [], []
        for c in cells:
            if c[2] not in _BLANK:
                cur.append(c)
            else:
                if cur: runs.append(cur)
                cur = []
        if cur: runs.append(cur)
        others = {cj: "".join(c[2] if c[2] not in _BLANK else "\0" for c in sorted(o)) for cj, o in cols.items() if cj != ci}
        for r in runs:
            if len(r) < MIN_RUN:
                continue
            hit: dict[int, int] = {}          # 起点 → 另一列号：该起点起 MIN_RUN 个字出现在另一列
            for st in range(len(r) - MIN_RUN + 1):
                w = "".join(c[2] for c in r[st:st + MIN_RUN])
                if len(set(w)) < 4:
                    continue
                for cj, o in others.items():
                    if w in o:
                        hit[st] = cj
                        break
            if not hit:
                continue
            lo, hi = min(hit), max(hit) + MIN_RUN
            seg = r[lo:hi]
            ghosts.append({"col": ci, "cells": [c[1] for c in seg], "text": "".join(c[2] for c in seg), "same_as_col": hit[min(hit)]})
    return {"ghost": ghosts, "empty_cells": empty if empty >= MIN_EMPTY else 0}


def scan(products, vol, pages=None) -> dict[int, dict]:
    out = {}
    for pg, cols in _pages(products, vol):
        if pages and pg not in pages:
            continue
        r = scan_page(cols)
        if r["ghost"] or r["empty_cells"]:
            out[pg] = r
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", required=True)
    ap.add_argument("--vol", required=True)
    ap.add_argument("--pages")
    a = ap.parse_args(argv)
    pages = {int(x) for x in a.pages.split(",")} if a.pages else None
    res = scan(a.products, a.vol, pages)
    for pg, r in sorted(res.items()):
        for g in r["ghost"]:
            print(f"⚠ 第{pg}页 重影：第{g['col']}列 {g['cells'][0]}…{g['cells'][-1]}（{len(g['cells'])}格「{g['text']}」）与第{g['same_as_col']}列重复")
        if r["empty_cells"]:
            print(f"⚠ 第{pg}页 空栏切成格：{r['empty_cells']} 个空字格")
    print(f"共 {len(res)} 页有告警（只告警）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
