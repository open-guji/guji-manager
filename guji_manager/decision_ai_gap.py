"""AI 级放行「写了没落」只读比对（GM2 12-22，GM3 要）：每本书 AI 放行格数 / 漏落进 book-text 的格数。

为什么不用 consumed-sweep --ai：AI 级 confirm 写入时 consumed 为空（NULL），sweep 只取 consumed=0 的行，AI 行根本不在里面。
这里按 Worker 的 ``rows_page``（按 seq 翻页，一次一个 level，串行）把本书 ai／human／reader 的 confirm 行拉到本机再算，
不 LIKE、不按 cell_key 逐格查、不碰 pending_items。

口径（漏落再分：现文本是 □ 空位＝真没落；是别的字＝落后被改过或与现文本冲突，补前要人看）：
- 每个（册, u）取现行裁定：有人裁（level=human，或 level=reader 且 confirmed=1）则人裁（最新 ts）赢，AI 行记「人裁已盖」；
  没有人裁，取最新 ts 的 AI confirm。
- 与 book-text 现文本比（``charnorm.same``，码位归一后同字算已落，所以 canon_release 归一与否都算对得上）：
  对得上＝已落；对不上＝漏落；u 不在现文本＝无格。
- 只读：不写中心库、不写 book-text。
"""
from __future__ import annotations

import json
from pathlib import Path

from .decision_consume import Book, cell_matches

HUMAN = ("human", "reader")


def _pull(dc, ws: str, level: str) -> list[dict]:
    out, cur = [], 0
    while True:
        rows, cur, more = dc.rows_page(ws, since_seq=cur, level=level)
        out += [r for r in rows if r.get("kind") == "confirm" and r.get("unit", "cell") == "cell" and r.get("u") is not None]
        if not more:
            return out


def _vol_of(book: str, names) -> str | None:
    from .u_migrate import book_of_prefix
    b = str(book or "")
    return b if b in names else book_of_prefix(b, list(names))


def classify(ai: list[dict], human: list[dict], names, lookup, same_for) -> dict:
    """纯函数：ai／human 行 → {vol: {ai_cells, human_covered, landed, gap, no_cell, gaps:[…]}}。"""
    hum: dict[tuple, dict] = {}
    for r in human:
        v = _vol_of(r.get("book"), names)
        if v is None or not (r.get("level") == "human" or (r.get("level") == "reader" and r.get("confirmed"))):
            continue
        k = (v, int(r["u"]))
        if k not in hum or str(r.get("ts")) > str(hum[k].get("ts")):
            hum[k] = r
    best: dict[tuple, dict] = {}
    for r in ai:
        v = _vol_of(r.get("book"), names)
        if v is None or not r.get("value"):
            continue
        k = (v, int(r["u"]))
        if k not in best or str(r.get("ts")) > str(best[k].get("ts")):
            best[k] = r
    out: dict[str, dict] = {}
    for (v, u), r in sorted(best.items()):
        o = out.setdefault(v, {"ai_cells": 0, "human_covered": 0, "landed": 0, "gap": 0, "gap_blank": 0, "gap_diff": 0, "no_cell": 0, "gaps": []})
        o["ai_cells"] += 1
        if (v, u) in hum:
            o["human_covered"] += 1
            continue
        cell = lookup(v, u)
        if cell is None:
            o["no_cell"] += 1
        elif cell_matches(cell, r, same_for(v)):
            o["landed"] += 1
        else:
            o["gap"] += 1
            o["gap_blank" if cell.get("c") in (None, "", "□", "〓", "▣") or cell.get("lacuna") else "gap_diff"] += 1   # 现文本是空位＝真没落；是别的字＝落后又被改过／冲突，要人看
            o["gaps"].append({"u": u, "cell_key": r.get("cell_key"), "ai": r["value"], "text": cell.get("c"), "id": r["id"],
                              "by": r.get("submitted_by"), "batch": r.get("batch"), "ts": r.get("ts")})
    return out


def compare(text_id: str, *, vols: set[str] | None = None, root: Path | None = None, client=None, book: Book | None = None,
            book_text_url: str | None = None) -> dict:
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = book or Book(text_id, ws, db, root or Path.home() / "land-web", book_text_url)
    ai = _pull(dc, ws, "ai")
    res = {"book": text_id, "ws": ws, "ai_rows": len(ai), "vols": {}, "total": {"ai_cells": 0, "human_covered": 0, "landed": 0, "gap": 0, "gap_blank": 0, "gap_diff": 0, "no_cell": 0}}
    if not ai:
        return res
    human = _pull(dc, ws, "human") + _pull(dc, ws, "reader")
    res["vols"] = {v: o for v, o in classify(ai, human, bk.names, bk.lookup, bk.same).items() if not vols or v in vols}
    for o in res["vols"].values():
        for k in res["total"]:
            res["total"][k] += o[k]
    return res


def main(argv=None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="guji decision ai-gap", description=__doc__.split("\n")[0])
    p.add_argument("books", nargs="+", help="书 ID（工作区 id）")
    p.add_argument("--out", help="把完整结果（含漏落格明细）写到这个 json 文件；缺省只打汇总")
    p.add_argument("--samples", type=int, default=5)
    p.add_argument("--vols", help="只看这些册（逗号分隔）")
    a = p.parse_args(argv)
    vols = {x.strip() for x in (a.vols or "").split(",") if x.strip()} or None
    full = {}
    for b in a.books:
        r = compare(b, vols=vols)
        full[b] = r
        t = r["total"]
        print(f"{b}\tAI放行格={t['ai_cells']}\t已落={t['landed']}\t漏落={t['gap']}（现文本空位{t['gap_blank']}／别的字{t['gap_diff']}）\t人裁已盖={t['human_covered']}\t无格={t['no_cell']}")
        for v, o in r["vols"].items():
            if o["gap"]:
                print(f"  册{v}\tAI={o['ai_cells']}\t漏落={o['gap']}\t样例={[(g['cell_key'], g['ai'], g['text']) for g in o['gaps'][:a.samples]]}")
    if a.out:
        Path(a.out).write_text(json.dumps(full, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0
