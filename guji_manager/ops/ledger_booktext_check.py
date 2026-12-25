"""只读核对：账里每个 u 的现格 ↔ 书文该格的 u（GM2 12-25，协调者令）。**不拦，只列**；换包放行和 ``uid`` 写账前后各跑一次看差。

    python -m guji_manager.ops.ledger_booktext_check --ledger <feedback/uid/<册>.jsonl> --book-text <book-text 的 NN.char.json> [--out 清单.tsv] [--pages 1-9]

对账里每个现行 u（作废号不查）：账现格 L、书文里这个 u 所在格 B、书文在 L 上的 u。分类（固定格式，列见 ``COLS``）：

- ``ok``：B＝L（不列）
- ``suffix``：只差 a／b 后缀（同一格的写法）
- ``shift1``：同页同列差一格（整列顺移）
- ``shift_n``：同页同列差多格
- ``other_col``：别页或别列
- ``bt_renumbered``：书文没有这个 u，且账现格 L 上书文是别的 u（书文换过号）
- ``bt_no_cell``：书文没有这个 u，账现格 L 上书文也没有号
- ``bt_no_page``：书文没有这一页
- ``bt_no_col``：书文这一页根本没有这一列（备选列格等，账有书文本来没有，不算差，单列）
- ``bt_has_retired``：书文里还挂着账已作废的 u（另列，不是账现行 u）

退出码恒 0；有差异时 stderr 给计数。列：册、u、账现格、书文里该u的格、书文在账现格上的u、类别。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

COLS = ("册", "u", "账现格", "书文里该u的格", "书文在账现格上的u", "类别")
_A = re.compile(r"^(-?\d+):(-?\d+):(-?\d+)([ab]?)$")


def _kind(L: str, B: str) -> str:
    a, b = _A.match(L), _A.match(B)
    if a and b:
        if a.groups()[:3] == b.groups()[:3]:
            return "suffix"
        if a[1] == b[1] and a[2] == b[2]:
            return "shift1" if abs(int(a[3]) - int(b[3])) == 1 else "shift_n"
    return "other_col"


def compare(cur: dict[str, int], retired: set[int], bt_u: dict[int, str], bt_at: dict[str, int],
            pages: set[int] | None = None, vol: str = "", bt_cols: set[tuple[int, int]] | None = None) -> list[tuple]:
    """纯函数。``cur``：账现行 {册:页:列:格 → u}（册段会去掉）；``bt_u``：书文 {u → 页:列:格}；``bt_at``：{页:列:格 → u}。"""
    rows = []
    for addr, u in sorted(cur.items(), key=lambda x: x[1]):
        L = addr.split(":", 1)[1] if addr.count(":") == 3 else addr
        pg = int(L.split(":")[0])
        if pages is not None and pg not in pages:
            continue
        B = bt_u.get(u)
        if B == L:
            continue
        here = bt_at.get(L)
        if B is not None:
            rows.append((vol, u, L, B, here if here is not None else "", _kind(L, B)))
        else:
            m = _A.match(L)
            if bt_cols is not None and m and int(m[1]) not in {p for p, _ in bt_cols}:
                kind = "bt_no_page"
            elif bt_cols is not None and m and (int(m[1]), int(m[2])) not in bt_cols:
                kind = "bt_no_col"
            else:
                kind = "bt_renumbered" if here is not None and here != u else "bt_no_cell"
            rows.append((vol, u, L, "", here if here is not None else "", kind))
    live = set(cur.values())
    for u, B in sorted(bt_u.items()):
        if u in retired and u not in live:
            rows.append((vol, u, "", B, bt_at.get(B, ""), "bt_has_retired"))
    return rows


def run(ledger_file, char_file, vol: str = "", pages: set[int] | None = None) -> list[tuple]:
    from ..uid.adopt import bt_cells
    from ..uid.ledger import Ledger
    import tempfile
    lf = Path(ledger_file)
    root = Path(tempfile.mkdtemp())
    (root / f"{lf.stem}.jsonl").write_text(lf.read_text(encoding="utf-8"), encoding="utf-8")
    led = Ledger.load(lf.stem, root)
    cells, _, _ = bt_cells(json.load(open(char_file, encoding="utf-8")))
    bt_u, bt_at = {}, {}
    bt_cols = {(p, int(a.split(":")[1])) for p, d in cells.items() for a in d}
    for d in cells.values():
        for a, (u, _c) in d.items():
            bt_u[u] = a
            bt_at[a] = u
    return compare(led.current(), led.retired(), bt_u, bt_at, pages, vol or lf.stem, bt_cols)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--book-text", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--pages", default=None)
    a = ap.parse_args(argv)
    pages = None
    if a.pages:
        pages = set()
        for part in a.pages.split(","):
            x, _, y = part.partition("-")
            pages.update(range(int(x), int(y or x) + 1))
    rows = run(a.ledger, a.book_text, pages=pages)
    out = open(a.out, "w", encoding="utf-8", newline="") if a.out else sys.stdout
    w = csv.writer(out, delimiter="\t")
    w.writerow(COLS)
    w.writerows(rows)
    if a.out:
        out.close()
    from collections import Counter
    print(f"账现行 u 与书文不一致 {len(rows)}：{dict(Counter(r[5] for r in rows))}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
