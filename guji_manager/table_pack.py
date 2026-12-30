"""把流水线认好的表格写成表格包（``ops/table_land.py`` 落书文要的 ``char.json``＋``cord.json``），中间不用手工录字。

一页要三份产物：``table_chars``（表格格子、短行、字框）、``table_order``（格内读序、哪些是注、合两路认法定的字）、``glyph_match``（``table_order`` 没定的字拿它的首选）。
都是纯函数，只读传进来的 JSON，不碰 cv 代码。坐标：产物是右上原点、裁后页图；书文 ``cord`` 是左上原点、网站页图（``canvas``）。

哪几页是哪张表、表名、表头占几栏，产物里没有，由 ``defs`` 给（写法见 ``tops``）。
"""
from __future__ import annotations

import re

from .table_cols import is_table_col
from .tables import CHAR_V09, CORD_V05, TableError

BASE = 1_000_000                # 列号＝块×1000000＋竖栏×10000＋横栏×100＋短行
TAIL = re.compile("(集|索|徐|師|正|集解|索[隱隐]|正[義义]|徐[廣广]|[師师]古|曰|云)$")      # 注文末了停在记号上：后面的话在下一格


def _open(doc: dict | None, kind: str) -> dict:
    return (doc or {}).get(kind, doc or {}) or {}


def _lines(cell: dict, order: dict | None, ids: dict[int, list[str]]) -> list[dict]:
    """一格的短行 ``{ids, note（第几字起是注，从 1）, dir, seg}``，照读序；空行 ``ids`` 是空的。"""
    old = []
    for ln in cell.get("lines") or []:
        first = {"note": 1, "mixed": ln.get("note_from") or 1}.get(ln.get("kind"))
        old.append({"no": ln["line"], "ids": ids.get(ln["line"], []) if ln.get("n") else [], "note": first, "dir": ln.get("dir"), "seg": ln.get("seg")})
    if not order:
        return old
    where = {i: ln["no"] for ln in old for i in ln["ids"]}
    new = [{"no": min(where.get(i, 0) for i in ln["ids"]), "ids": ln["ids"], "note": ln.get("note"), "dir": ln.get("dir"), "seg": ln.get("seg")}
           for ln in order["lines"] if ln.get("ids")]
    for b in (ln for ln in old if not ln["ids"]):               # 定读序那步不写空行：按原来的位置插回去
        k = next((k for k, ln in enumerate(new) if ln["no"] > b["no"]), len(new))
        new.insert(k, b)
    while new and not new[-1]["ids"]:
        new.pop()
    return new


PENDING = "table_unreviewed"        # 待审原因（cv 码表 `pending_reasons.json`）：表格里机器认的字，没到放行的线


def released(read: dict | None, gap: float) -> bool:
    """这个字放不放行（直接当定下的字写进书文）：人裁钉住的，或两路认字一致、合分比第二名高出 ``gap`` 以上的。
    其余的字写成待审（``pending_reason``，带机器暂定的字）。依据：史記三册 6,164 个这样的字只有 8 个与金标不同（2026-12-29 量）。"""
    return bool(read) and (bool(read.get("pin")) or (bool(read.get("same")) and float(read.get("gap", 0)) >= gap))


def page_pack(page: int, chars: dict, order: dict | None, match: dict | None, canvas: dict, release: float | None = None) -> tuple[dict, dict, dict]:
    """一页 → ``(char 的一页, cord 的一页, 待看)``。``待看``：没认出来的字、没字框的字。

    ``release`` 给了（两路合分的分差门槛，缺省不给＝旧做法：认出什么写什么）：只放行 ``released`` 的字，其余写成待审格
    （``pending_reason``，``c`` 是机器暂定的字，没认出写 □），格号记进 ``待看["pending"]``。人裁钉住的格（``table_order``
    的 ``reads[].pin``）永远放行；钉与现在的格线对不上的格（``table_layout.unbound_pins``）里的字一律待审。"""
    lay, idx = chars["table_layout"], chars["table_char_index"]
    W = float((lay.get("image_size") or [canvas["width"]])[0])
    k = canvas["width"] / W
    recs = {c["id"]: c for col in idx["columns"] if is_table_col(col["col"]) for c in col["chars"]}
    line_ids = {col["col"]: [c["id"] for c in col["chars"]] for col in idx["columns"] if is_table_col(col["col"])}
    said = {c["id"]: c.get("char") or next((x[0] for x in c.get("candidates") or []), None)
            for col in _open(match, "glyph_match").get("columns") or [] for c in col["chars"]}
    od = _open(order, "table_order")
    said |= {r["id"]: r["char"] for r in od.get("reads") or [] if r.get("char")}
    moved = {(o["tab"], *o["at"]): o for o in od.get("cells") or []}
    reads = {r["id"]: r for r in od.get("reads") or []}
    unbound = {tuple(u["at"]) for u in lay.get("unbound_pins") or []}

    def box(x0, y0, x1, y1):
        return [round((W - x1) * k), round(y0 * k), max(1, round((x1 - x0) * k)), max(1, round((y1 - y0) * k))]
    cols, boxes, tabs, areas, todo = [], [], [], [], {"unread": [], "nobox": [], **({"pending": []} if release is not None else {})}
    for t in lay.get("tables") or []:
        cells = []
        for cell in t["cells"]:
            row, tier = cell["at"]
            xs, ys = [q[0] for q in cell["quad"]], [q[1] for q in cell["quad"]]
            cells.append({"at": [row, tier], "box": box(min(xs), min(ys), max(xs), max(ys))})
            base = t["tab"] * BASE + row * 10_000 + tier * 100
            ids = {n - base: v for n, v in line_ids.items() if base < n < base + 100}
            for no, ln in enumerate(_lines(cell, moved.get((t["tab"], row, tier)), ids), 1):
                out = []
                for n, i in enumerate(ln["ids"], 1):
                    a = f"{page}:{base + no}:{n}"
                    if i not in said:
                        todo["unread"].append(a)
                    x = {"a": a, "c": said.get(i) or "□"}
                    if release is not None and ((t["tab"], row, tier) in unbound or not released(reads.get(i), release)):
                        x["pending_reason"] = PENDING
                        todo["pending"].append(a)
                    if ln["note"] and n >= ln["note"]:
                        x["lane"] = "solo"
                    if (ln["seg"] or 1) > 1:
                        x["seg"] = ln["seg"]
                    out.append(x)
                    if i in recs:
                        boxes.append({"a": a, "box": box(*recs[i]["bbox_page"])})
                    else:
                        todo["nobox"].append(a)
                cols.append({"col": base + no, "kind": "table", "tab": t["tab"], "pos": [row, tier, no], **({"dir": "h"} if ln["dir"] == "h" else {}), "cells": out})
        if not cells:
            continue
        x0, y0 = min(c["box"][0] for c in cells), min(c["box"][1] for c in cells)
        x1, y1 = max(c["box"][0] + c["box"][2] for c in cells), max(c["box"][1] + c["box"][3] for c in cells)
        tabs.append({"tab": t["tab"], "size": list(t["size"])})
        areas.append({"tab": t["tab"], "box": [x0, y0, x1 - x0, y1 - y0], "cells": cells})
    cols.sort(key=lambda c: c["col"])
    return {"page": page, "columns": cols, "tables": tabs}, {"page": page, "canvas": canvas, "cells": boxes, "tables": areas}, todo


def carry_notes(pages: list[dict], defs: list[dict]) -> list[str]:
    """一条注写不下，接到下一竖栏同一横栏（常常跨页）：上一格末了是半个「集解」「索隱」「徐廣曰」一类的记号，本格就接着是注。
    单看一页分不出来，所以整册一起做。改了的格号给回来。"""
    got = []
    for d in defs:
        last: dict[int, str] = {}
        for pg in pages:
            cells: dict[tuple, list] = {}
            for c in pg["columns"]:
                if c.get("kind") == "table" and _in(d, pg["page"], c["tab"]):
                    cells.setdefault(tuple(c["pos"][:2]), []).extend(c["cells"])
            for (row, tier), xs in sorted(cells.items()):
                if not xs:
                    continue
                head = [x for x in xs if x.get("lane") != "solo"]
                if head and xs[0] is head[0] and TAIL.search(last.get(tier, "")):
                    for x in xs:
                        x["lane"] = "solo"
                    got.append(f"{pg['page']}:{row}.{tier}")
                note = [x["c"] for x in xs if x.get("lane") == "solo"] if xs[-1].get("lane") == "solo" else []
                last[tier] = "".join(note)[-6:]
    return got


def _ends(d: dict) -> tuple[tuple[int, int], tuple[int, int]]:
    (lo, hi) = d["pages"]
    return (lo, 1) if isinstance(lo, int) else tuple(lo), (hi, 99) if isinstance(hi, int) else tuple(hi)


def span(d: dict) -> range:
    lo, hi = _ends(d)
    return range(lo[0], hi[0] + 1)


def _in(d: dict, page: int, tab: int) -> bool:
    lo, hi = _ends(d)
    return lo <= (page, tab) <= hi


def tops(defs: list[dict], pages: list[dict]) -> list[dict]:
    """顶层 ``tables[]``。``defs`` 一张表一条：``{"id", "title", "pages": [起, 止], "head": {"strips", "tiers"}, "join": [接着上一页同一竖栏的页]}``；
    一页上有几块、分属两张表的，起止写成 ``[页, 块]``。``group``、``row`` 照抄。"""
    out = []
    for d in defs:
        parts = [{"page": p["page"], **({"tab": t["tab"]} if t["tab"] != 1 else {}), **({"join": True} if t["tab"] == 1 and p["page"] in d.get("join", ()) else {})}
                 for p in pages for t in p["tables"] if _in(d, p["page"], t["tab"])]
        if not parts:
            raise TableError(f"{d['id']}：{d['pages']} 一张表也没有")
        out.append({"id": d["id"], "title": d["title"], "row": d.get("row", "strip"), "head": d.get("head") or {"strips": 1, "tiers": 1},
                    **({"group": d["group"]} if d.get("group") else {}), "parts": parts})
    return out


def build(text_id: str, vol: str, defs: list[dict], products: dict[int, tuple], canvases: dict[int, dict],
          release: float | None = None) -> tuple[dict, dict, dict]:
    """整册：``products[页] = (table_chars, table_order, glyph_match)`` → ``(char, cord, 报告)``。``release`` 见 ``page_pack``。"""
    pages, cords, rep = [], [], {"unread": [], "nobox": [], "carried": [], **({"pending": []} if release is not None else {})}
    want = [p for d in defs for p in span(d)]
    rep["missing"] = [p for p in sorted(set(want)) if p not in products or p not in canvases]
    for p in sorted(set(want) - set(rep["missing"])):
        a, b, todo = page_pack(p, *products[p], canvases[p], release)
        if not a["tables"]:
            rep["missing"].append(p)
            continue
        pages.append(a)
        cords.append(b)
        rep["unread"] += todo["unread"]
        rep["nobox"] += todo["nobox"]
        if release is not None:
            rep["pending"] += todo["pending"]
    rep["carried"] = carry_notes(pages, defs)
    char = {"$schema": CHAR_V09, "version": "0.1.0", "book_id": text_id, "volume": int(vol), "u_max": 0, "tables": tops(defs, pages), "pages": pages}
    return char, {"$schema": CORD_V05, "book_id": text_id, "volume": int(vol), "pages": cords}, rep
