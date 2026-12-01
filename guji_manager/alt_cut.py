"""离线按格号取框时认 row_segment `alt_cut` 的备选切法列（cv `products.alt_view` 的轻量 dict 版）。

收尾（char_decide／旧名 seed_admit）定下改用备选切法的列记在产物 `alt_cols`（`alt_select=admit`），
旧包记在 align_ref 的 `alt_cols`。这些列的格框要读 cell_shrink `char_index.alt_columns` 那份；
两份格号 slot/sub 同号，不能混在一张表里查。能用 cv `read_view`（产物仓）的地方用它，这里给只拿到
产物目录／单个 json 的读者用（审页裁图、排除名单改绑等）。
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .products_io import decide_dir, layer_strict


def pick_columns(ci: dict, alt_cols=(), want=()) -> list[dict]:
    """页内各列取哪一份切法：`alt_cols` 里的列（收尾定下改用备选切法）取 `alt_columns` 那份；
    其余列取主切法，但主切法里找不到 `want` 里本列的格号、备选那份有时也取备选（不知道 alt_cols 时兜底，
    如 char_decide 选了备选切法的 `2:19:11:12a`）。格号 slot/sub 两份同号，所以不能两份混在一个表里查。"""
    main = ci.get("columns") or []
    alt: dict = {}
    for c in ci.get("alt_columns") or []:
        # 一列多份备选（cv row_segment `alt_k`，12-01）：只认每列第一份（a1；旧产物没有 alt_id 读作 a1），
        # 与 cv `PageCells.with_alt`、cell_shrink 只给 a1 出字块一致；a2 起等下游按 alt_id 分键后再认
        if (c.get("alt_id") or "a1") == "a1":
            alt.setdefault(c.get("col"), c)
    if not alt:
        return main
    alt_cols = set(alt_cols or ())
    want_by_col: dict[int, set[str]] = defaultdict(set)
    for i in want or ():
        try:
            want_by_col[int(i.split(":")[2])].add(i)
        except (IndexError, ValueError):
            pass
    out = []
    for c in main:
        a = alt.get(c.get("col"))
        if a is not None:
            ids = {x.get("id") for x in c.get("chars", [])}
            aids = {x.get("id") for x in a.get("chars", [])}
            w = want_by_col.get(c.get("col"), set())
            if c.get("col") in alt_cols or (w - ids and (w - ids) <= aids):
                c = a
        out.append(c)
    seen = {c.get("col") for c in main}
    out += [a for k, a in alt.items() if k not in seen]   # 主切法没有的列
    return out


def page_alt_cols(root: Path | str, page: int) -> frozenset:
    """`root`（一册的产物目录，含 char_decide/ 或 seed_admit/、align_ref/）里这一页改用备选切法的列；读不到为空。"""
    root = Path(root)
    for f, admit in ((decide_dir(root) / f"p{page:04d}.json", True), (root / "align_ref" / f"p{page:04d}.json", False)):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        try:
            d = layer_strict(raw) if admit else raw.get("align_ref", raw)
        except KeyError:
            d = raw
        got = frozenset(int(x) for x in (d.get("alt_cols") or ()))
        if got:
            return got
    return frozenset()
