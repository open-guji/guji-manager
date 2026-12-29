# -*- coding: utf-8 -*-
"""全书重复叶扫描（GM2，12-28；全唐文线提：060 p94–97 ＝ 059 p181–184 装订重装，书文出两遍，登 text_skip_pages 前没人发现）。

只读书文（book-text 的 ``<册>.char.json``），逐页取字串，找「页首 14 字或页尾 14 字相同、且前 120 字相似度 >0.9」的页对（跨册也比）。
**只报不改**：输出「哪页重复哪页」和相似度，留哪页由书线定（做法见 guji-agent 1-新书启动/特殊情况/装订重复叶-文本跳页-text_skip_pages漏登.md）。

分档（看**全页**相似度，不看首尾几个字）：
- 强＝全页相似度 ≥0.98（装订重复叶：059:181–184 ≈ 060:94–97 是 1.0，082:104–105 ≈ 106–107 是 1.0／0.99，095:74 ≈ 75 差一个异体字 0.99）；
- 弱＝其余（真文本里同题重出常这样：全唐文同一策问放在不同作者名下，078:18–19 与 105:35–36 首尾同、全页 0.97；
  079:13、079:182、080:6 前 8 列相同第 9 列不同——那是真文本，不动）。弱的只列出来，不算命中数。
放过：已登记 ``text_skip_pages`` 的页（册 yaml，经 ``text_skip.skip_pages``）、书文几乎没字的页（<40 字）、首尾串里 □ 太多或只有一两种字的页。
一桶（同一个首／尾串）超过 ``max_bucket`` 页的不两两比（套话页，比了也只出噪声），在报告里记「大桶」。
用法：
  python -m guji_manager.ops.dup_leaf_scan --bt <book-text 的 Book 目录> --book 995ejelvk0 [--vols 059,060] [--vol-file 060=/旧版/060.char.json] --out 重复叶.tsv
"""
from __future__ import annotations

import argparse
import difflib
import json
from collections import defaultdict
from pathlib import Path

HEAD = 14
SIM_LEN = 120
SIM_MIN = 0.9
STRONG_FULL = 0.98
MIN_CHARS = 40
MAX_BUCKET = 8


def page_text(page: dict) -> str:
    """一页书文字串：按列号顺序、列内按格序拼，□ 保留（占位也算位置）。"""
    cols = sorted((c for c in page.get("columns") or [] if c.get("cells")), key=lambda c: c.get("col", 0))
    return "".join(str(x.get("c") or "") for c in cols for x in c["cells"])


def load_volume(path: Path) -> dict[int, str]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return {int(p["page"]): page_text(p) for p in doc.get("pages") or []}


def _usable(key: str) -> bool:
    return len(key) == HEAD and key.count("□") <= 3 and len(set(key)) >= 5


def scan(texts: dict[tuple[str, int], str], skipped: set[tuple[str, int]] | None = None, *, max_bucket: int = MAX_BUCKET) -> dict:
    """texts：{(册, 页): 字串}。→ {"pairs": [...], "big_buckets": [...]}；pairs 每项 {a, b, 档, 相似度, 头同, 尾同}。"""
    skipped = skipped or set()
    heads, tails = defaultdict(list), defaultdict(list)
    for k, t in texts.items():
        if k in skipped or len(t) < MIN_CHARS:
            continue
        if _usable(t[:HEAD]):
            heads[t[:HEAD]].append(k)
        if _usable(t[-HEAD:]):
            tails[t[-HEAD:]].append(k)
    cand: dict[tuple, set] = defaultdict(set)
    big = []
    for kind, idx in (("头", heads), ("尾", tails)):
        for key, ks in idx.items():
            if len(ks) < 2:
                continue
            if len(ks) > max_bucket:
                big.append({"串": key, "位": kind, "页数": len(ks)})
                continue
            ks = sorted(ks)
            for i in range(len(ks)):
                for j in range(i + 1, len(ks)):
                    cand[(ks[i], ks[j])].add(kind)
    pairs = []
    for (a, b), kinds in cand.items():
        ta, tb = texts[a], texts[b]
        sim = difflib.SequenceMatcher(None, ta[:SIM_LEN], tb[:SIM_LEN], autojunk=False).ratio()
        if sim <= SIM_MIN:
            continue
        full = difflib.SequenceMatcher(None, ta, tb, autojunk=False).ratio() if max(len(ta), len(tb)) <= 600 else \
            difflib.SequenceMatcher(None, ta[:600], tb[:600], autojunk=False).ratio()
        pairs.append({"a": a, "b": b, "档": "强" if full >= STRONG_FULL else "弱", "相似度": round(sim, 3), "全页相似度": round(full, 3),
                      "头同": "头" in kinds, "尾同": "尾" in kinds})
    pairs.sort(key=lambda x: (x["档"] != "强", x["a"], x["b"]))
    return {"pairs": pairs, "big_buckets": big}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bt", required=True, help="book-text 仓的 Book 目录")
    ap.add_argument("--book", required=True)
    ap.add_argument("--vols", help="册号，逗号分隔（缺省全书）")
    ap.add_argument("--vol-file", action="append", default=[], help="册=文件，用这份旧书文代替现行（回放登记前的书文）")
    ap.add_argument("--no-skip", action="store_true", help="不读册配置的 text_skip_pages（回放用）")
    ap.add_argument("--out", help="命中写成 tsv")
    a = ap.parse_args(argv)
    b = a.book
    d = Path(a.bt) / b[-3] / b[-2] / b[-1] / b / "default"
    files = {f.name.split(".")[0]: f for f in sorted(d.glob("*.char.json"))}
    for kv in a.vol_file:
        v, p = kv.split("=", 1)
        files[v] = Path(p)
    vols = a.vols.split(",") if a.vols else sorted(files)
    texts, skipped = {}, set()
    for v in vols:
        for p, t in load_volume(files[v]).items():
            texts[(v, p)] = t
        if not a.no_skip:
            try:
                from ..text_skip import skip_pages
                skipped |= {(v, p) for p in skip_pages(f"{int(v)}" if v.isdigit() else v)}
            except Exception:  # noqa: BLE001 —— 读不到册配置当没有登记（报得多不是少）
                pass
    r = scan(texts, skipped)
    strong = [x for x in r["pairs"] if x["档"] == "强"]
    print(f"{b}：{len(vols)} 册 {len(texts)} 页；强命中 {len(strong)} 对，弱 {len(r['pairs']) - len(strong)} 对，大桶 {len(r['big_buckets'])}")
    for x in r["pairs"]:
        print(f"  {x['档']} {x['a'][0]}:{x['a'][1]} ≈ {x['b'][0]}:{x['b'][1]} 前120相似度 {x['相似度']} 全页 {x['全页相似度']}（头同 {x['头同']} 尾同 {x['尾同']}）")
    if a.out:
        Path(a.out).write_text("\n".join("\t".join(map(str, row)) for row in [["书", "档", "册甲", "页甲", "册乙", "页乙", "前120相似度", "全页相似度", "头同", "尾同"]] +
                               [[b, x["档"], *x["a"], *x["b"], x["相似度"], x["全页相似度"], x["头同"], x["尾同"]] for x in r["pairs"]]) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
