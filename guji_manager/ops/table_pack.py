"""流水线认好的表格 → 表格包（再交给 ``ops/table_land.py`` 落书文）。

读一册的产物目录（``table_chars``、``table_order``、``glyph_match``，每页一个 ``p0001.json``）和书文 ``cord`` 的 ``canvas``，写 ``char.json``、``cord.json``。
只写包，不动书文；落书文前先看报告里没认出来的字和缺的页。

用法（guji 环境里）：
  python -m guji_manager.ops.table_pack 988g3f0wsu 11 --products <工作区>/products/11 --cord <book-text>/…/default/11.cord.json --defs tables.json --out <包目录>

``--defs``：``[{"id": "t11-4", "title": "漢興以來諸侯年表", "pages": [95, 164], "head": {"strips": 1, "tiers": 1}, "join": [97]}]``
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .. import table_pack as P


def _load(d: Path, kind: str, page: int) -> dict | None:
    f = next(iter(sorted((d / kind).glob(f"p{page:04d}*.json"))), None)
    return json.loads(f.read_text(encoding="utf-8")) if f else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m guji_manager.ops.table_pack", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text_id")
    ap.add_argument("vol", help="册号，写法同 book-text 的文件名（如 08）")
    ap.add_argument("--products", required=True, type=Path, help="这一册的产物目录")
    ap.add_argument("--cord", required=True, type=Path, help="书文这一册的 cord.json（只取 canvas）")
    ap.add_argument("--defs", required=True, type=Path, help="哪几页是哪张表")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--release-gap", type=float, default=0.4, help="放行门槛：两路认字一致且合分比第二名高出这么多的字才直接写，其余写成待审（缺省 0.4）；人裁钉住的格永远放行")
    ap.add_argument("--no-release", action="store_true", help="旧做法：认出什么写什么，不分放行与待审")
    a = ap.parse_args(argv)
    defs = json.loads(a.defs.read_text(encoding="utf-8"))
    canvases = {int(p["page"]): p["canvas"] for p in json.loads(a.cord.read_text(encoding="utf-8"))["pages"]}
    products = {}
    for p in {p for d in defs for p in P.span(d)}:
        if chars := _load(a.products, "table_chars", p):
            products[p] = (chars, _load(a.products, "table_order", p), _load(a.products, "glyph_match", p))
    char, cord, rep = P.build(a.text_id, a.vol, defs, products, canvases, None if a.no_release else a.release_gap)
    a.out.mkdir(parents=True, exist_ok=True)
    for k, d in (("char", char), ("cord", cord)):
        (a.out / f"{k}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    n = sum(len(c["cells"]) for p in char["pages"] for c in p["columns"])
    print(f"{a.out}：{len(char['tables'])} 张表，{len(char['pages'])} 页，{n} 字；跨格续注 {len(rep['carried'])} 格")
    for k, w in (("missing", "没有表格产物的页"), ("unread", "没认出来的字（写成 □）"), ("nobox", "没有字框的字"),
                 ("pending", "待审的字（没到放行线；写了机器暂定的字，带 pending_reason）")):
        if rep.get(k):
            print(f"  {w} {len(rep[k])}：{'、'.join(map(str, rep[k][:20]))}{'……' if len(rep[k]) > 20 else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
