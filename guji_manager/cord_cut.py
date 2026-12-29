"""给现有 cord 补切缝折线 `cells[].cut`，别的一个字不动（2026-12-29 Web 来信 #244／#245）。

导出从 PR 2552 起带 `cut`，已经进 book-text 的册要等下次换包才有。这里用**同一套换坐标**
（`formats/cut_lines.py` 的 `page_mappers`＋`cell_cut`）单独补上。

只补核得过的格，核不过的跳过并记数：

- 页：cord 里记的产物来历（`producers.cv.products_sha` 的 border_detect／row_segment／cell_shrink）与现行产物逐个相同；
  页带 `cells_sha` 的另须与现行 `page_cells_sha` 相同。任一不同整页跳过。
- 页：cord 页图 sha 就是 CV 跑批的原图（换过网站页图坐标的页先不补）。
- 格：按导出同一套算出的字框与 cord 里的 `box` 逐值相同（书线手改过框的格不补，格号对不上的也会落在这里）。

自查：去掉本次补的 `cut` 后必须与原件逐值相同、原件按同一排版写回必须逐字节相同，任一不满足就整册不写。
不改 `$schema`、`box`、`u`、`fr`、`cells_sha`、字。

    python -m guji_manager.cord_cut --products <产物根> --volume <册> --cord <NNN.cord.json> [--write]
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections import Counter
from pathlib import Path

PROV_STEPS = ("border_detect", "row_segment", "cell_shrink")
_KEY = re.compile(r"^(\d+):(\d+):(-?\d+)([a-z]*)$")


class Refused(Exception):
    """自查不过：整册不写。"""


def page_reason(cpage: dict, shas: dict, raw_sha: str | None, cells_sha: str | None) -> str | None:
    """这一页能不能补；不能返回原因。`shas` 现行产物 sha，`raw_sha` 现行切分用的原图，`cells_sha` 现行页状态戳。"""
    cv = (cpage.get("producers") or {}).get("cv") or {}
    old = cv.get("products_sha") or {}
    for s in PROV_STEPS:
        if not old.get(s) or old[s] != shas.get(s):
            return f"产物已换（{s}）"
    if cpage.get("cells_sha") and cpage["cells_sha"] != cells_sha:
        return "cells_sha 与现行不同"
    if not raw_sha or (cpage.get("image") or {}).get("sha256") != raw_sha:
        return "页图不是 CV 原图"
    return None


def add_page_cuts(cpage: dict, boxes: dict, cuts: dict, n: Counter) -> list[dict]:
    """在 `cpage`（会改）上补 `cut`，返回补过的格。`boxes`／`cuts`：(列, 格, 子格) → 现行字框／折线。"""
    done = []
    for cell in cpage.get("cells") or []:
        m = _KEY.match(str(cell.get("a") or ""))
        if not m or int(m.group(1)) != cpage.get("page"):
            n["格号认不出（叠格等）"] += 1
            continue
        key = (int(m.group(2)), int(m.group(3)), m.group(4))
        cu = cuts.get(key)
        if not cu:
            continue
        if "cut" in cell:
            n["原已有 cut"] += 1
        elif boxes.get(key) != cell.get("box"):
            n["框与现行不同"] += 1
        else:
            cell["cut"] = copy.deepcopy(cu)
            done.append(cell)
    return done


def backfill(raw: str, geometry, dumps) -> tuple[str, dict]:
    """原文 → (新文, 报告)。`geometry(cpage)` → (跳过原因, boxes, cuts)；`dumps` 是 cord 的排版。"""
    orig = json.loads(raw)
    if dumps(orig) != raw:
        raise Refused("原件按现行排版写回与现状不一致，补了会带出格式改动")
    new = copy.deepcopy(orig)
    n: Counter = Counter()
    skipped: dict[str, list[int]] = {}
    added: list[dict] = []
    pages_hit = 0
    for cpage in new.get("pages") or []:
        why, boxes, cuts = geometry(cpage)
        if why:
            skipped.setdefault(why, []).append(cpage.get("page"))
            continue
        done = add_page_cuts(cpage, boxes, cuts, n)
        pages_hit += bool(done)
        added += done
    out = dumps(new)
    check = json.loads(out)
    if check != new:
        raise Refused("写出的内容读回与内存不一致")
    before = {(p.get("page"), c.get("a")) for p in orig.get("pages") or [] for c in p.get("cells") or [] if "cut" in c}
    for p in check.get("pages") or []:
        for c in p.get("cells") or []:
            if (p.get("page"), c.get("a")) not in before:
                c.pop("cut", None)
    if check != orig:
        raise Refused("除 cut 外内容有变化")
    rep = {"pages": len(orig.get("pages") or []), "pages_added": pages_hit, "cells_added": len(added),
           "cells_not_added": dict(n), "pages_skipped": skipped}
    return out, rep


def product_geometry(store, book: str):
    """现行产物 → `backfill` 要的 `geometry(cpage)`；字框与折线的取法照 `formats/guji_page_cv.from_cv_products`。"""
    from ._cv import ProductMissing, cells_step, page_key, read_view
    from .formats.cut_lines import cell_cut, page_mappers
    from .formats.guji_page import quad_bounds, tr_bbox_to_xywh
    from .formats.guji_page_cv import _manifest_row
    from .uid.source import page_cells_sha

    def geometry(cpage: dict):
        page = cpage.get("page")
        key = page_key(page)
        rows = {s: _manifest_row(store, book, s, key) or {} for s in PROV_STEPS}
        why = page_reason(cpage, {s: r.get("sha256") for s, r in rows.items()},
                          (rows["border_detect"].get("upstream") or {}).get("raw_page"),
                          page_cells_sha(book, page, store) if cpage.get("cells_sha") else None)
        if why:
            return why, {}, {}
        try:
            cells = read_view(store, book, cells_step(book), key, "cells")
            chars = read_view(store, book, "cell_shrink", key, "char_index")
        except ProductMissing:
            return "产物缺页", {}, {}
        if cells is None or chars is None:
            return "产物缺页", {}, {}
        mappers, W = page_mappers(store, book, key)
        if not W:
            return "没有列窗（column_warp／column_crop）", {}, {}
        cuts, quads = {}, {}
        for col in cells.columns:
            for c in col.cells:
                k = (col.col, c.slot, c.sub or "")
                if c.quad_page:
                    quads[k] = c.quad_page
                if c.kind != "blank":
                    cu = cell_cut(c, mappers.get(col.col), W)
                    if cu:
                        cuts[k] = cu
        ink = {(col.col, ch.slot, ch.sub or ""): tr_bbox_to_xywh(ch.bbox_page, W) for col in chars.columns for ch in col.chars
               if ch.bbox_page is not None and ch.cell_type != "empty"}
        boxes = {k: ink.get(k) or tr_bbox_to_xywh(quad_bounds(q), W) for k, q in quads.items()}
        boxes.update(ink)
        return None, boxes, cuts

    return geometry


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m guji_manager.cord_cut", description="给现有 cord 补 cells[].cut")
    ap.add_argument("--products", required=True, help="产物根（其下 <册>/<步>/）")
    ap.add_argument("--volume", required=True, help="册（产物目录名）")
    ap.add_argument("--cord", required=True, help="NNN.cord.json")
    ap.add_argument("--write", action="store_true", help="写回 cord；缺省只出报告")
    a = ap.parse_args(argv)
    from ._cv import ProductStore
    from .formats.guji_char_cord import dumps
    path = Path(a.cord)
    raw = path.read_bytes().decode("utf-8")
    try:
        out, rep = backfill(raw, product_geometry(ProductStore(Path(a.products)), a.volume), dumps)
    except Refused as e:
        print(f"✗ 不写：{e}", file=sys.stderr)
        return 2
    rep["written"] = bool(a.write and out != raw)
    if rep["written"]:
        path.write_bytes(out.encode("utf-8"))
    print(json.dumps(rep, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
