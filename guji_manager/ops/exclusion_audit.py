# -*- coding: utf-8 -*-
"""排除名单版心规则行审计：按位置判「真版心／误排书名行」，并核页图摘要（GM2 12-26，CV0／WYG 三国志、后汉书「欽定四庫全書」误排）。

起因：三国志中心库 `config/crop_exclusions.jsonl` 里 12-13／14 用 guji-agent 旧版 `banxin_exclude.py` 追加的规则行
（evidence 带 ``banxin_col:<题>``），判据只有「列开头 6 字里 ≥4 个与题名对位相同」，把**卷首叶右起第 1 列大字题名「欽定四庫全書」**
（正文书名行）当版心整列排掉。规则源头在 guji-agent 模板（WYG 12-24 已改：加页码奇偶＋外缘位置判据），不在 manager／cv；
本模块是 manager 侧的**消费端核对**，名单里已有的行再按同一位置判据审一遍，谁都能跑。

位置判据（文渊阁四库：奇数页版心在左，偶数页在右；只看位置，不看图判字）：
- 版心侧外缘列＝奇数页「本页有字列里列号最大的那列」、偶数页「第 1 列」→ ``真版心``（排除对）；
- 其他列（含奇数页第 1 列＝卷首叶题名列、页中间列）→ ``误排``（该放出来）；
- 整页没有书文的页、卷首叶前两页 → ``待查``（不猜）。
``odd_side`` 缺省 left；版心在另一侧的书传 right。

页图摘要：规则行可带 ``page_sha256``（该页原图 sha256）。核对时与现行页表里该页的 sha256 比：
不一致＝换过图，旧行指的版心列地址不能套到新图 → ``旧图行``（报出，不放行不删）；没带摘要的 → 计 ``无摘要``。
`stamp()` 给没带摘要的行补上现行摘要（只在确认「现在的图就是排除时看的图」时用）。
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Callable

TRUE_BANXIN = "真版心"
MISFIRE = "误排"
UNKNOWN = "待查"
OLD_IMAGE = "旧图行"


def is_banxin_rule(row: dict) -> bool:
    return any(str(x).startswith("banxin") for x in (row.get("evidence") or []))


def read_rows(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def split_id(iid: str) -> tuple[str, int, int] | None:
    p = str(iid).split(":")
    if len(p) < 3:
        return None
    try:
        return p[0], int(p[1]), int(p[2])
    except ValueError:
        return None


def judge(page: int, col: int, text_cols: list[int], odd_side: str = "left") -> str:
    """一列的位置判据。text_cols＝本页有字列的列号（右起 1 起）。"""
    if not text_cols or page <= 2:      # 卷首叶（前两页，奇偶与版心侧对不上，如后汉书 21:2:1）不猜
        return UNKNOWN
    left_side = (page % 2 == 1) == (odd_side == "left")
    # 外缘列没有书文字时（版心列常为空／□）也算：左侧版心＝列号 ≥ 有字列最大号，右侧＝列号 ≤ 有字列最小号
    edge = col >= max(text_cols) if left_side else col <= min(text_cols)
    return TRUE_BANXIN if edge else MISFIRE


def audit(rows: list[dict], cols_of: Callable[[str, int], list[int]], odd_side: str = "left",
          sha_of: Callable[[str, int], str | None] | None = None) -> dict:
    """→ {"columns": {(册,页,列): {"verdict","n","stale","unstamped"}}, "count": {判定: 列数}}。只看规则行。"""
    g: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if not is_banxin_rule(r):
            continue
        k = split_id(r.get("instance_id", ""))
        if k:
            g[k].append(r)
    out, cnt = {}, defaultdict(int)
    for (v, p, c), rs in sorted(g.items()):
        verdict = judge(p, c, cols_of(v, p), odd_side)
        stale = unst = 0
        if sha_of:
            cur = sha_of(v, p)
            for r in rs:
                s = r.get("page_sha256")
                if not s:
                    unst += 1
                elif cur and s != cur:
                    stale += 1
        out[(v, p, c)] = {"verdict": verdict, "n": len(rs), "stale": stale, "unstamped": unst}
        cnt[verdict] += 1
        if stale:
            cnt[OLD_IMAGE] += 1
    return {"columns": out, "count": dict(cnt)}


def stamp(rows: list[dict], sha_of: Callable[[str, int], str | None]) -> int:
    """给规则行补 page_sha256（已有的不动）。返回补了几行。"""
    n = 0
    for r in rows:
        if not is_banxin_rule(r) or r.get("page_sha256"):
            continue
        k = split_id(r.get("instance_id", ""))
        s = sha_of(k[0], k[1]) if k else None
        if s:
            r["page_sha256"] = s
            n += 1
    return n


def booktext_cols(book_text: Path, text_id: str) -> Callable[[str, int], list[int]]:
    """从 book-text 的 char.json 取各页有字列号（缓存按册）。"""
    cache: dict[str, dict[int, list[int]]] = {}

    def f(vol: str, page: int) -> list[int]:
        if vol not in cache:
            fp = Path(book_text) / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default" / f"{int(vol):02d}.char.json"
            m: dict[int, list[int]] = {}
            if fp.is_file():
                for pg in json.loads(fp.read_text(encoding="utf-8")).get("pages") or []:
                    cs = [int(c.get("col", c.get("n", 0))) for c in pg.get("columns") or []
                          if any((x.get("c") or "") not in ("", "□") for x in c.get("cells") or [])]
                    if cs:
                        m[int(pg["page"])] = cs
            cache[vol] = m
        return cache[vol].get(page, [])
    return f


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--exclusions", required=True, help="crop_exclusions.jsonl")
    ap.add_argument("--book-text", required=True)
    ap.add_argument("--text-id", required=True)
    ap.add_argument("--odd-side", default="left", choices=["left", "right"])
    ap.add_argument("--out", default=None, help="逐列结果 TSV")
    a = ap.parse_args(argv)
    res = audit(read_rows(Path(a.exclusions)), booktext_cols(Path(a.book_text), a.text_id), a.odd_side)
    print(json.dumps(res["count"], ensure_ascii=False))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write("册\t页\t列\t格数\t判定\n")
            for (v, p, c), d in res["columns"].items():
                f.write(f"{v}\t{p}\t{c}\t{d['n']}\t{d['verdict']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
