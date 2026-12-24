# -*- coding: utf-8 -*-
"""归一键与已有人裁的冲突扫描（ZM 12-24；殿本「用户点键形、现字是值形，系统当没改动、不落字」229 格的预防）。

加归一键（book-text scripts/codepoints.json、中心库 ws config/codepoints.yaml、册 yaml）之前先跑：
对每个键 K→V，找「该格最新人裁（level=human）的字＝K，而 book-text 现字＝V」的格——这些格加键后用户点的 K 会被当成「没改动」不落字，
书文也永远是 V。要么不加键，要么这些格先按用户点的字落成 K（再去键），要么挂「用户定过保留」（用户明说）。

用法：python -m guji_manager.ops.norm_conflicts <ws> <书ID> --codepoints <codepoints.json> --text-root <book-text 检出根> [--keys 刋,卷] [-o 冲突.tsv]
退出码：有冲突 1；没有 0。只读。纯函数 ``find_conflicts`` 单测。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def norm_map(cp: dict, book_id: str) -> dict[str, str]:
    """同 book-text validate_text_format.codepoint_map_for：default < books[book_id]，值 null＝本书去掉；`_vols` 忽略（保守：按全册算）。"""
    m = dict(cp.get("default") or {})
    for k, v in ((cp.get("books") or {}).get(book_id) or {}).items():
        if k == "_vols":
            continue
        if v is None:
            m.pop(k, None)
        else:
            m[k] = v
    return m


def find_conflicts(norm: dict[str, str], cells: dict[tuple[str, int], tuple[str, str]], latest: dict[tuple[str, int], tuple[str, str]],
                   keys: set[str] | None = None) -> list[dict]:
    """cells：{(册, u): (格号, 书文现字)}；latest：{(册, u): (最新人裁字, ts)}。返回冲突行（人裁字是键、书文字＝它的值）。"""
    out = []
    for (vol, u), (val, ts) in latest.items():
        if val not in norm or (keys and val not in keys):
            continue
        a, cur = cells.get((vol, u), (None, None))
        if cur is not None and cur == norm[val] and cur != val:
            out.append({"册": vol, "格号": a, "u": u, "人裁字(键)": val, "书文现字(值)": cur, "人裁时间": ts})
    return sorted(out, key=lambda r: (r["册"], r["u"]))


def load_cells(text_root: Path, book_id: str) -> dict[tuple[str, int], tuple[str, str]]:
    cells = {}
    for f in sorted(Path(text_root).glob(f"Book/*/*/*/{book_id}/default/*.char.json")):
        vol = f.name.split(".")[0]
        d = json.loads(f.read_text(encoding="utf-8"))
        for pg in d.get("pages", []):
            for col in pg.get("columns", []):
                for x in col.get("cells", []):
                    if x.get("u") is not None and x.get("c"):
                        cells[(vol, int(x["u"]))] = (x["a"], x["c"])
    return cells


def load_latest_human(ws: str) -> dict[tuple[str, int], tuple[str, str]]:
    from ..decisions_client import DecisionsClient
    latest: dict[tuple[str, int], tuple[str, str]] = {}
    for d in DecisionsClient().iter(ws, level="human"):
        if d.get("kind") != "confirm" or d.get("u") is None or not d.get("value"):
            continue
        k = (str(d.get("book")), int(d["u"]))
        ts = str(d.get("ts") or "")
        if k not in latest or ts >= latest[k][1]:
            latest[k] = (d["value"], ts)
    return latest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ws")
    ap.add_argument("book_id")
    ap.add_argument("--codepoints", required=True)
    ap.add_argument("--text-root", required=True)
    ap.add_argument("--keys", help="只查这些键（逗号分隔，缺省查本书全部键）")
    ap.add_argument("-o", dest="out")
    a = ap.parse_args(argv)
    norm = norm_map(json.loads(Path(a.codepoints).read_text(encoding="utf-8")), a.book_id)
    keys = {k for k in (a.keys or "").split(",") if k} or None
    rows = find_conflicts(norm, load_cells(Path(a.text_root), a.book_id), load_latest_human(a.ws), keys)
    by = {}
    for r in rows:
        by.setdefault(r["人裁字(键)"], 0)
        by[r["人裁字(键)"]] += 1
    print(f"归一键 {len(norm)} 个，冲突格 {len(rows)}：{dict(sorted(by.items(), key=lambda kv: -kv[1]))}")
    if a.out:
        cols = ["册", "格号", "u", "人裁字(键)", "书文现字(值)", "人裁时间"]
        Path(a.out).write_text("\t".join(cols) + "\n" + "".join("\t".join(str(r[c]) for c in cols) + "\n" for r in rows), encoding="utf-8")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
