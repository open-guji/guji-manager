"""3→4 残留清单（用户 12-13 同意的格式；GM3 12-14）：书线交第四步时附一份 TSV 放书仓 `reports/`。

内容：①仍开着的待审格（网站 /api/pending 现取，册、格、u、成因码、成因细类、机器首选、整理本字）；
②专名 `new_candidate`／`ambiguous` 条数与清单（book-text 里 `<册>.entity.json` 的 target.status）。
报数只认网站待审：本脚本的待审数就是 /api/pending 的 cells 数，不自己扣减。标点、专名类别未过验收线的另列由人填（`--note`）。

用法：
    python tools/dianjiao/residue_list.py --book 988g89tszv --vols 32,35 --book-text <book-text>/Book/s/z/v/988g89tszv/default --out reports/residue
    （--from-dir 读已存好的 <册>.pending.json，离线用；--base 默认 https://www.openguji.com）
输出：<out>-pending.tsv、<out>-entity.tsv、<out>-summary.md。
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from collections import Counter
from pathlib import Path


def fetch_pending(base: str, book: str, vol: int, from_dir: Path | None) -> list[dict]:
    if from_dir:
        p = from_dir / f"{vol}.pending.json"
        if not p.exists():
            p = from_dir / f"{vol:02d}.pending.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        return d["cells"] if isinstance(d, dict) else d
    for t in range(4):
        try:
            from guji_manager.pending_doc import fetch_pending_doc
            return fetch_pending_doc(book, str(vol), script="guji-residue-list", timeout=40)["cells"]   # Worker 口（12-24），found=false→[]
        except Exception:                                       # 偶发 503，重取
            time.sleep(3 * (t + 1))
    raise SystemExit(f"取不到 {book} 册 {vol} 的待审（重试 4 次）")


def pending_rows(cells: list[dict], vol: int) -> list[list[str]]:
    rows = []
    for c in cells:
        top = c.get("lib_top") or []
        m = (top[0].get("c") if top and isinstance(top[0], dict) else (top[0] if top else "")) or ""
        rows.append([str(vol), c.get("cell", ""), str(c.get("u", "")), c.get("pending_reason", ""),
                     c.get("pending_reason_cause_detail") or c.get("pending_reason_detail") or "", m, c.get("refc") or ""])
    return rows


def entity_rows(book_text: Path, vols: list[int]) -> list[list[str]]:
    rows = []
    for v in vols:
        f = book_text / f"{v:02d}.entity.json"
        if not f.exists():
            f = book_text / f"{v}.entity.json"
        if not f.exists():
            continue
        for e in json.loads(f.read_text(encoding="utf-8")).get("entities", []):
            st = (e.get("target") or {}).get("status", "")
            if st in ("new_candidate", "ambiguous"):
                rows.append([str(v), e.get("id", ""), e.get("type", ""), e.get("text", ""), st, (e.get("anchor") or {}).get("start", ""), str(e.get("u_start", ""))])
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--book", required=True)
    ap.add_argument("--vols", required=True, help="如 1-33 或 32,35")
    ap.add_argument("--book-text", type=Path, required=True, help="book-text 书目录（含 <册>.entity.json）")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--from-dir", type=Path)
    ap.add_argument("--base", default="https://www.openguji.com")
    ap.add_argument("--note", default="", help="未过验收线的标点／专名类别（人填，写进 summary）")
    a = ap.parse_args(argv)
    vols: list[int] = []
    for part in a.vols.split(","):
        lo, _, hi = part.partition("-")
        vols += list(range(int(lo), int(hi or lo) + 1))
    prow: list[list[str]] = []
    for v in vols:
        prow += pending_rows(fetch_pending(a.base, a.book, v, a.from_dir), v)
    erow = entity_rows(a.book_text, vols)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    hp = ["册", "格", "u", "成因码", "成因细类", "机器首选", "整理本字"]
    he = ["册", "条目", "类型", "名", "状态", "起点格", "u"]
    pp, ep = Path(f"{a.out}-pending.tsv"), Path(f"{a.out}-entity.tsv")
    pp.write_text("\n".join("\t".join(r) for r in [hp] + prow) + "\n", encoding="utf-8")
    ep.write_text("\n".join("\t".join(r) for r in [he] + erow) + "\n", encoding="utf-8")
    byr, bye = Counter(r[3] for r in prow), Counter(r[4] for r in erow)
    md = [f"# 3→4 残留清单 {a.book}", "", f"- 册：{a.vols}（{len(vols)} 册）", f"- 待审格：**{len(prow)}**（网站 /api/pending）", *[f"  - {k or '（无成因码）'}：{n}" for k, n in byr.most_common()],
          f"- 专名 new_candidate／ambiguous：**{len(erow)}**", *[f"  - {k}：{n}" for k, n in bye.most_common()]]
    if a.note:
        md += ["", f"未过验收线的类别：{a.note}"]
    Path(f"{a.out}-summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"待审 {len(prow)} 格、专名残留 {len(erow)} 条 → {pp}／{ep}／{a.out}-summary.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
