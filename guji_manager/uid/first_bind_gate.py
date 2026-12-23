"""首次建账闸（GM2 12-23，全上古文 003 标 main 自动建账、002 同理）。

页上有按格号记的旧裁定（没有 u），而这页现行切分与那些裁定对不上（整页换列、改过竖线）时，首次入账把「格号」当成身份发号，
之后补 u、迁移裁定都会把旧裁定绑到隔壁格。这里只在**账里还没有这一页**（首次入账）时查：这页上按格号记的裁定
（AI、机器、人、读者都算）与现行切分同一格号上的字不同（或该格号没有格）的占 ≥ ``FRAC``、且条数 ≥ ``MIN_N``，
就判可疑页，整次不入账（``FirstBindSuspect``），列出页号。``GUJI_UID_FIRST_BIND_OK=1`` 放行（确认过的）。
读不到裁定库（没令牌、网络）不拦，只在提示里说没查。"""
from __future__ import annotations

import os
import sys

MIN_N = 3
FRAC = 0.5


class FirstBindSuspect(SystemExit):
    def __init__(self, book: str, pages: dict):
        self.pages = dict(pages)
        lst = "；".join(f"第 {p} 页 {a}/{b} 条对不上" for p, (a, b) in sorted(pages.items())[:12])
        super().__init__(f"✗ {book}：{len(pages)} 页首次入账前发现按格号记的旧裁定与现行切分大面积对不上（疑似换列、改过竖线）：{lst}。"
                         "账没建（标 main 本身不受影响）。先把这些页的旧裁定按旧包坐标迁移（补 u 副本）再建账；"
                         "核过确实可以按格号建，才设 GUJI_UID_FIRST_BIND_OK=1")


def load_rulings(book: str) -> list[tuple[str, str]] | None:
    """这册全部裁定（四个级别）的 (cell_key, value)；读不到返回 None。"""
    try:
        from ..col_leak import ws_id
        from ..decisions_client import DecisionsClient
        ws = ws_id()
        if not ws:
            return None
        dc = DecisionsClient()
        out: list[tuple[str, str]] = []
        for level in ("ai", "machine", "human", "reader"):
            cur = 0
            while True:
                rows, cur, more = dc.rows_page(ws, since_seq=cur, level=level, book=str(book))
                out += [(str(r.get("cell_key") or ""), str(r.get("value") or "")) for r in rows
                        if r.get("u") is None and r.get("cell_key") and r.get("value")]
                if not more:
                    break
        return out
    except BaseException:  # noqa: BLE001 —— 没令牌／网络：不拦
        return None


def suspect_pages(cuts: dict[int, dict[str, str | None]], rulings: list[tuple[str, str]],
                  min_n: int = MIN_N, frac: float = FRAC) -> dict[int, tuple[int, int]]:
    """cuts：{页: {格号: 现行字}}（首次入账的页）；rulings：[(cell_key, 字)]（没有 u 的）。返回 {页: (对不上条数, 总条数)}。"""
    tot: dict[int, set] = {}
    bad: dict[int, set] = {}
    for k, v in rulings:
        parts = k.split(":")
        if len(parts) < 4 or not parts[1].isdigit():
            continue
        p = int(parts[1])
        if p not in cuts:
            continue
        key = (k, v)
        tot.setdefault(p, set()).add(key)
        if cuts[p].get(k) != v:
            bad.setdefault(p, set()).add(key)
    return {p: (len(bad.get(p, ())), len(t)) for p, t in tot.items()
            if len(t) >= min_n and len(bad.get(p, ())) / len(t) >= frac}


def check(book: str, first_pages: dict, rulings=None) -> dict[int, tuple[int, int]]:
    """first_pages：{页: Cut}（账里还没有的页）。返回可疑页；闸关了或读不到裁定返回空。"""
    if not first_pages or os.environ.get("GUJI_UID_FIRST_BIND_OK") == "1":
        return {}
    rs = rulings if rulings is not None else load_rulings(book)
    if rs is None:
        print(f"ⓘ {book}：没读到裁定库，首次建账闸没查", file=sys.stderr)
        return {}
    cuts = {int(p): {c.id: c.c for c in (cut.cells or [])} for p, cut in first_pages.items()}
    return suspect_pages(cuts, rs)
