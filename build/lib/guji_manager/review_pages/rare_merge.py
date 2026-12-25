"""少见字全套合并出页（WYG P0-E，12-21；原 ai-team 少见字与形近字-全套统一-2026-12-20/merge_rare.py，三书各自出页会重复判同一个字，用户 12-19 定「按整套统一」）。

两步：
  rare-merge  --src 汉书=cells.tsv [--src 后汉书=…]… --out DIR
      读各书 `guji pending-stats` 的 cells.tsv，只取少见字类待审（lib_missing／lib_unrecognized／lib_sparse_dissent，正文），按整理本字合并去重：
      写 `全套少见字合并表.tsv`（字、全套格数、各书格数、涉及书数、原因分布、机器首选前 3）与 `pool.jsonl`（每格一行：book／cell／ref／top／reason）。
      全套合计 > --max-per-char（缺省 4）格的字不进页池——那是库问题（如后汉书书口「考證」239 格），不是少见字；列在表里 `类` 列写「库问题」。
  rare-items  --pool pool.jsonl --book 汉书 --shrink-dir 'products/{vol}/cell_shrink' --pages-dir 'data_full/{vol}' --out DIR
      一本书的页池 → 按 cell_shrink 紧框裁图（pad 0，**不用 row_segment 外扩框**：外扩带进界行线，12-20 用户误以为是未入库原因）
      → 按 seg-hardgate/cq 排除 cut-gate≥0.5 的格（见 cq_exclude）→ 每页 ≤--per-page（缺省 80）格的 `items_pN.jsonl`（跨书的字先出）。
      再用 `review-pages build char_card --items items_pN.jsonl --no-rest-ok --next-ok …` 出页。
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
from pathlib import Path

REASONS = ("lib_missing", "lib_unrecognized", "lib_sparse_dissent")


def read_pool(srcs: dict[str, str], reasons=REASONS, vol_width: int = 2) -> tuple[list[dict], dict]:
    from .. import volkey
    pool, nonbody = [], collections.Counter()
    for book, path in srcs.items():
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("pending_reason") not in reasons:
                    continue
                if r.get("kind") != "body":
                    nonbody[book] += 1
                    continue
                vol = volkey.r2_key(str(int(volkey.label_key(r["vol"]))), vol_width)
                pool.append({"book": book, "cell": f"{vol}:{r['cell']}", "ref": r.get("ref") or "(空)", "top": r.get("top") or "",
                             "reason": r["pending_reason"]})
    return pool, dict(nonbody)


def merge(pool: list[dict], books: list[str], max_per_char: int = 4) -> list[dict]:
    by: dict[str, dict] = {}
    for r in pool:
        d = by.setdefault(r["ref"], {"ref": r["ref"], "cells": collections.defaultdict(list), "reasons": collections.Counter(), "tops": collections.Counter()})
        d["cells"][r["book"]].append(r["cell"])
        d["reasons"][r["reason"]] += 1
        d["tops"][r["top"]] += 1
    rows = []
    for d in by.values():
        n = {b: len(d["cells"].get(b, [])) for b in books}
        tot = sum(n.values())
        rows.append({**d, "n": n, "total": tot, "nbooks": sum(1 for b in books if n[b]),
                     "cls": "库问题" if tot > max_per_char else "少见字"})
    rows.sort(key=lambda r: (-r["nbooks"], -r["total"], r["ref"]))
    return rows


def cmd_merge(a) -> int:
    srcs = {}
    for s in a.src:
        k, _, v = s.partition("=")
        if not v:
            raise SystemExit(f"--src 要 书名=cells.tsv：{s!r}")
        srcs[k] = v
    pool, nonbody = read_pool(srcs, vol_width=a.vol_width)
    rows = merge(pool, list(srcs), a.max_per_char)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    with open(out / "全套少见字合并表.tsv", "w", encoding="utf-8") as f:
        f.write("整理本字\t类\t全套格数\t" + "\t".join(srcs) + "\t涉及书数\t原因分布\t机器首选(前3)\n")
        for r in rows:
            f.write(f"{r['ref']}\t{r['cls']}\t{r['total']}\t" + "\t".join(str(r['n'][b]) for b in srcs) + f"\t{r['nbooks']}\t"
                    + " ".join(f"{k}:{v}" for k, v in r["reasons"].most_common()) + "\t"
                    + " ".join(f"{k}:{v}" for k, v in r["tops"].most_common(3)) + "\n")
    keep = {r["ref"] for r in rows if r["cls"] == "少见字"}
    with open(out / "pool.jsonl", "w", encoding="utf-8") as f:
        for r in pool:
            if r["ref"] in keep:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    n_ok = sum(r["total"] for r in rows if r["cls"] == "少见字")
    print(json.dumps({"chars": len(rows), "page_chars": len(keep), "page_cells": n_ok, "lib_problem_chars": len(rows) - len(keep),
                      "multi_book_chars": sum(1 for r in rows if r["nbooks"] >= 2 and r["cls"] == "少见字"), "nonbody_skipped": nonbody},
                     ensure_ascii=False))
    return 0


def cmd_items(a) -> int:
    from . import crop, cq_exclude
    from .. import seg_hardgate
    pool = [json.loads(x) for x in Path(a.pool).read_text(encoding="utf-8").splitlines() if x.strip()]
    mine = [r for r in pool if r["book"] == a.book]
    multi = collections.Counter()
    for r in pool:
        multi[r["ref"]] += 1
    nb = collections.defaultdict(set)
    for r in pool:
        nb[r["ref"]].add(r["book"])
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    ws = seg_hardgate.ws_from_env()
    if not a.no_cq_exclude:
        mine, st = cq_exclude.exclude_items([dict(r, id=r["cell"]) for r in mine], ws, a.cq_min, say=lambda m: print(m, file=sys.stderr))
    else:
        mine = [dict(r, id=r["cell"]) for r in mine]
    ids = [r["id"] for r in mine]
    res = crop.crop_cells(ids, a.shrink_dir, a.pages_dir, out / "crops", a.page_name, pad=0)
    img = {Path(p).stem.replace("_", ":"): p for p in res["ok"]}
    items = []
    for r in sorted(mine, key=lambda r: (-len(nb[r["ref"]]), r["ref"], r["id"])):
        if r["id"] not in img:
            continue
        items.append({"id": r["id"], "pre": r["ref"], "pre_conf": "mid", "img": img[r["id"]],
                      "kind": f"{r['reason']} 机器首选{r['top']}"})
    pages = [items[i:i + a.per_page] for i in range(0, len(items), a.per_page)]
    for n, pg in enumerate(pages, 1):
        (out / f"items_p{n}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pg), encoding="utf-8")
    print(json.dumps({"book": a.book, "pool_cells": len(mine), "cropped": len(items), "missing_crop": len(res["missing"]),
                      "pages": len(pages), "out": str(out)}, ensure_ascii=False))
    return 0


def add_parsers(sub) -> None:
    p = sub.add_parser("rare-merge", help="少见字全套合并：多本书 pending-stats cells.tsv → 合并表＋页池（≥5 格的字归库问题不上页）")
    p.add_argument("--src", action="append", required=True, help="书名=cells.tsv，可重复")
    p.add_argument("--out", required=True); p.add_argument("--max-per-char", type=int, default=4)
    p.add_argument("--vol-width", type=int, default=2)
    p = sub.add_parser("rare-items", help="一本书的页池 → cell_shrink 紧框裁图、排除 cut-gate 高分格、每页 ≤N 格的 items_pN.jsonl")
    p.add_argument("--pool", required=True); p.add_argument("--book", required=True, help="页池里的书名（rare-merge --src 的名）")
    p.add_argument("--shrink-dir", required=True, help="cell_shrink 目录，可用 {vol}")
    p.add_argument("--pages-dir", required=True, help="原页图目录，可用 {vol}")
    p.add_argument("--page-name", default="{page}.png"); p.add_argument("--out", required=True)
    p.add_argument("--per-page", type=int, default=80)
    p.add_argument("--no-cq-exclude", action="store_true"); p.add_argument("--cq-min", type=float, default=0.5)


def run(a) -> int:
    return {"rare-merge": cmd_merge, "rare-items": cmd_items}[a.cmd](a)
