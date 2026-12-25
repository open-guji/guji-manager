"""终包须盖住账现行格（GM2 12-25，三国志14 换后账里留着 383 个终包没有的旧格的教训；换包收尾检查，只告警）。

账（``feedback/uid/<册>.jsonl`` 各页最新一行）里现行的格，终包 cell_shrink 里没有 → 列出（按页、按「书文里还用不用」分）：
  书文不用  book-text 这册没有这个 u／这格 → 可退号（``uid advance`` 用终包再入一次，旧格记 gone）；
  书文在用  book-text 里有这格 → 先别退，要书线看（书文和终包不是同一切分）。
``python3 -m guji_manager.ops.ledger_vs_pack --ws <ws> --vol 14 --products <包根> [--char <14.char.json>]``；换包收尾可调 ``uncovered(led, products, vol, char)``。
退号只许退「书文里不用、又没有人裁和待审卡」的格——人裁／卡要另查（这里只看书文）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def pack_cell_keys(products, vol) -> set[str]:
    d = Path(products) / vol / "cell_shrink"
    out: set[str] = set()
    for f in sorted(d.glob("p*.json")) if d.is_dir() else ():
        try:
            ci = (json.loads(f.read_text(encoding="utf-8")).get("char_index") or {})
        except (OSError, ValueError):
            continue
        for col in ci.get("columns") or []:
            for ch in col.get("chars") or []:
                i = str(ch.get("id") or "")
                if i.count(":") >= 3:
                    out.add(i.split(":", 1)[1])
    return out


def row_segment_keys(products, vol) -> set[str]:
    """row_segment 里的全部格（含 kind=blank 的空列／空格）：账按它入号，cell_shrink 的 char_index 只列有墨的字块，不能拿它当格集
    （12-25 后汉书29 真换后「终包没有、账现行 2,782 格」全是空列的 blank 格，误报）。键同账：页:列:格（夹注带 a/b）。"""
    d = Path(products) / vol / "row_segment"
    out: set[str] = set()
    for f in sorted(d.glob("p*.json")) if d.is_dir() else ():
        try:
            page = int(f.stem[1:])
            raw = json.loads(f.read_text(encoding="utf-8"))
            cols = ((raw.get("cells") if isinstance(raw.get("cells"), dict) else raw) or {}).get("columns") or []
        except (OSError, ValueError):
            continue
        for col in cols:
            for c in col.get("cells") or []:
                slot = c.get("slot", c.get("pos"))
                if slot is not None:
                    out.add(f"{page}:{col.get('col')}:{slot}{c.get('sub') or ''}")
    return out


def uncovered(led, products, vol, char: dict | None = None) -> dict:
    """返回 {"cells": {格: u}, "book_uses": [格…], "free": [格…], "pages": {页: 数}}；包里一格都没有（没取到）时返回 {"error": …}。"""
    pk = pack_cell_keys(products, vol)
    if not pk:
        return {"error": "包里没有 cell_shrink 格，没比"}
    pk = pk | row_segment_keys(products, vol)          # 空列／空格（kind=blank）账里有号、cell_shrink 没有：不算「终包没有」
    n = lambda k: k.split(":", 1)[1] if k.count(":") >= 3 else k
    cur = {n(k): int(u) for k, u in led.current().items()}
    miss = {k: u for k, u in cur.items() if k not in pk}
    book_u: set[int] = set()
    if char:
        for p in char.get("pages") or []:
            for col in p.get("columns") or []:
                for c in col.get("cells") or []:
                    if c.get("u") is not None:
                        book_u.add(int(c["u"]))
    uses = sorted(k for k, u in miss.items() if u in book_u)
    free = sorted(k for k, u in miss.items() if u not in book_u)
    pages: dict[int, int] = {}
    for k in miss:
        pages[int(k.split(":")[0])] = pages.get(int(k.split(":")[0]), 0) + 1
    return {"cells": miss, "book_uses": uses, "free": free, "pages": dict(sorted(pages.items()))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws", required=True)
    ap.add_argument("--vol", required=True)
    ap.add_argument("--products", required=True)
    ap.add_argument("--branch", default="dev")
    a = ap.parse_args(argv)
    import tempfile
    from ..datastore.d1conn import query_source
    from . import uid_book_diff as UBD
    from ..uid.ledger import Ledger
    w = Path(tempfile.mkdtemp(prefix="lvp_"))
    with query_source("GM2/ledger_vs_pack"):
        r0 = UBD.pull_ledger(a.ws, a.vol, w)
    led = Ledger.load(a.vol, Path(r0) / "feedback" / "uid")
    r = uncovered(led, a.products, a.vol, UBD.fetch_char(a.ws, a.vol, a.branch))
    if "error" in r:
        print("⚠", r["error"])
        return 1
    print(f"账现行格里终包没有的：{len(r['cells'])} 格（书文在用 {len(r['book_uses'])}、书文不用可退 {len(r['free'])}），页 {r['pages']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
