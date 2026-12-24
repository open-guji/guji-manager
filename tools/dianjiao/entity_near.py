#!/usr/bin/env python3
"""entity_near：标完专名后查「一字之差」——已标的人名、地名、官名、书名里，有没有一个形近字认错（裘日修→裘曰修、素間→素問）。

只看**已经标出来的专名**，不拿名表去套正文：没断出专名就按字面套会带错（「金玉滿堂」会套成人名「王滿堂」），
两字名在真实待审格上只对约三成（2026-12-24 实测，70 册）。
每个专名里的形近字，换成同组另一字后，用三样证据比：
  - 名表：book-index 实体库有没有换字后的名字、有没有现在这个名字；
  - 本次扫到的各书已标专名里，两种写法各出现几次；
  - cv 的上下文模型（`clustering/ctx_ngram`，就是产物 context_layered 用的那份）左右各两字选哪个字、几成把握。
报出条件（满足一条）：
  N1 模型把握 ≥0.9 选另一字，且名表只有另一写法，或另一写法出现次数 ≥3 且 ≥ 现写法 3 倍；
  N2 模型把握 ≥0.99 选另一字，且名表有另一写法；
  N3 三字以上的名字，名表只有另一写法（目录页等前后文没意义的地方，模型帮不上，靠这条）。
**只报不改**：报出的多数是刻本就这样刻（12-24 实测 176 处里真误字 35 处），逐格看书影再裁；两种写法名表都有的也可能是名表自己错。
大太、刺剌、叚段刻本常通用，误报最多，缺省不报（--all-groups 打开）。

用法：python3 entity_near.py <书仓/default 目录>... --book-index <book-index 仓根> --out 清单.tsv [--all-groups] [--jobs 4]
要能 import open_guji_cv（模型索引缺了自动取回）。多给几部书，次数那条证据才有用。
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor

HAN = re.compile(r"^[\u3400-\u9fff\U00020000-\U0003ffff]+$")
NOISY = ({"大", "太"}, {"刺", "剌"}, {"叚", "段"})
MAX_LEN = 12
COLS = ("书", "册", "格", "u", "类型", "专名", "第几字", "现字", "疑作", "规则", "模型选", "把握",
        "名表有现写法", "名表有疑作", "现写法次数", "疑作次数", "上下文")


def entity_names(path: str) -> list[str]:
    """一条实体的本名＋别名。"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(d, dict):
        return []
    alts = [a if isinstance(a, str) else (a.get("name") or a.get("text")) for a in d.get("alt_names") or []]
    return [n for n in [d.get("primary_name"), *alts] if n and len(n) >= 2 and HAN.match(n)]


def load_names(root: str, jobs: int = 4) -> set[str]:
    fs = glob.glob(os.path.join(root, "Entity", "**", "*.json"), recursive=True)
    with ProcessPoolExecutor(jobs) as ex:
        return {n for ns in ex.map(entity_names, fs, chunksize=2000) for n in ns}


def load_volume(path: str) -> tuple[collections.Counter, list[dict]]:
    """一册的专名计数，和每个专名的字、格号、前后文。"""
    with open(path[: -len(".entity.json")] + ".char.json", encoding="utf-8") as f:
        cells = [c for p in json.load(f)["pages"] for col in p["columns"] for c in col["cells"]]
    text = [(c.get("c") or "□")[0] for c in cells]
    at = {c["u"]: i for i, c in enumerate(cells) if "u" in c}
    with open(path, encoding="utf-8") as f:
        ents = json.load(f)["entities"]
    book = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(path))))
    vol = os.path.basename(path)[: -len(".entity.json")]
    cnt, out = collections.Counter(), []
    for e in ents:
        a, z = at.get(e.get("u_start")), at.get(e.get("u_end"))
        if a is None or z is None or not 1 <= z - a < MAX_LEN:
            continue
        name = "".join(text[a:z + 1])
        cnt[name] += 1
        out.append({"book": book, "vol": vol, "type": e.get("type"), "name": name,
                    "cells": [(c.get("a"), c["u"]) for c in cells[a:z + 1]],
                    "L": "".join(text[max(0, a - 8):a]), "R": "".join(text[z + 1:z + 9])})
    return cnt, out


def verdict(name: str, alt: str, picked: bool, p: float, names, cnt) -> str | None:
    """现名 name、换一字后的 alt；picked＝模型正好选了换成的那个字。返回规则号。"""
    has, has_alt, n, n_alt = name in names, alt in names, cnt[name], cnt[alt]
    if picked and p >= 0.9 and ((has_alt and not has) or (n_alt >= 3 and n_alt >= 3 * n)):
        return "N1"
    if picked and p >= 0.99 and has_alt:
        return "N2"
    if len(name) >= 3 and has_alt and not has:
        return "N3"
    return None


def variant_pairs(groups) -> set[frozenset]:
    """组里其实是同一个字两种写法的对（异体表同义，或近形登记表登记成异体）：刻本两写并存，不报。"""
    from open_guji_cv.clustering.variants import VariantMap
    from open_guji_cv.groups import near_registry
    sem, reg = VariantMap.load().semantic, near_registry.load().by_type("variant")
    return {frozenset((a, b)) for g in groups for a in g for b in g if a != b
            and (sem(a) == sem(b) or any(a in v.chars and b in v.chars for v in reg))}


def check(ents, names, cnt, lm, all_groups: bool = False, variants: set | frozenset = frozenset()) -> list[tuple]:
    rows = []
    for e in ents:
        name = e["name"]
        for j, c in enumerate(name):
            for g in lm.groups_of([c]):
                op = lm.judge(g, e["L"] + name[:j], name[j + 1:] + e["R"])
                for q in lm.groups[g]:
                    if q == c or frozenset((c, q)) in variants or (not all_groups and {c, q} in NOISY):
                        continue
                    alt = name[:j] + q + name[j + 1:]
                    r = verdict(name, alt, op.char == q, op.p, names, cnt)
                    if r:
                        a, u = e["cells"][j]
                        rows.append((e["book"], e["vol"], a, u, e["type"], name, j + 1, c, q, r, op.char, f"{op.p:.4f}",
                                     int(name in names), int(alt in names), cnt[name], cnt[alt],
                                     f"{(e['L'] + name[:j])[-8:]}【{c}】{(name[j + 1:] + e['R'])[:8]}"))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+", help="书仓里各书的 default 目录")
    ap.add_argument("--book-index", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--all-groups", action="store_true", help="连大太、刺剌也报")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    try:
        from open_guji_cv.clustering import ctx_ngram
    except ImportError:
        print("本机 cv 太旧，没有上下文模型（要 v0.12.22 或 dev）：把 PYTHONPATH 指到 cv dev 的检出再跑。"
              "别去掉模型硬跑，只剩名表一条证据时九成以上是误报", file=sys.stderr)
        return 2
    lm = ctx_ngram.shared()
    if lm is None:
        print("上下文模型索引取不到（open_guji_cv models/ctx_ngram_v1/index.npz），不跑", file=sys.stderr)
        return 2
    fs = [f for d in a.dirs for f in sorted(glob.glob(os.path.join(d, "*.entity.json")))
          if os.path.exists(f[: -len(".entity.json")] + ".char.json")]
    names = load_names(a.book_index, a.jobs)
    if not fs or not names:
        print(f"没有可查的：册 {len(fs)}、名表 {len(names)}", file=sys.stderr)
        return 2
    cnt, ents = collections.Counter(), []
    with ProcessPoolExecutor(a.jobs) as ex:
        for n, es in ex.map(load_volume, fs):
            cnt += n
            ents += es
    rows = check(ents, names, cnt, lm, a.all_groups, variant_pairs(lm.groups))
    with open(a.out, "w", encoding="utf-8") as o:
        o.write("\t".join(COLS) + "\n")
        o.writelines("\t".join(map(str, r)) + "\n" for r in rows)
    by = collections.Counter(r[9] for r in rows)
    print(f"册 {len(fs)}　专名 {len(ents)}　名表 {len(names)}　可疑 {len(rows)}：" + "、".join(f"{k} {v}" for k, v in sorted(by.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
