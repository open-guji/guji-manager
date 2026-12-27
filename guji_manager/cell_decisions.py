"""按「书＋册＋u」取同格裁定的共用函数（GM2 12-27，0.8.199）。

**u 每册各自编号，跨册会撞**（汉书 01 册与 25 册都有 u11927；12-27 GM2 的反查脚本只按 u 对，把别册的裁定当成「更晚裁定」，
误判了 8 格）。任何「按 u 查裁定」的代码都走这里：SQL 里 ``u IN (…)`` 取回来，再按册（册号归一，038＝38＝vol38）过滤。
text_decision 的册列是 ``book``；调用方传 ``rows``（字典，含 book、u）或让本模块去查。
"""
from __future__ import annotations

from typing import Iterable


def norm_vol(v) -> str:
    """册号归一：'038'／'38'／'vol38' → '38'；非数字册（如 'a'）原样去空白。"""
    s = str(v if v is not None else "").strip()
    if s.lower().startswith("vol"):
        s = s[3:]
    return str(int(s)) if s.isdigit() else s


def for_cells(rows: Iterable[dict], pairs: Iterable[tuple]) -> dict[tuple, list[dict]]:
    """``rows`` 是只按 u 取回的决定行（字典，带 book、u）；``pairs`` 是要的 (册, u)。
    返回 {(归一册, u): [行…]}，别册同号的不进来。"""
    want = {(norm_vol(b), int(u)) for b, u in pairs}
    out: dict[tuple, list[dict]] = {k: [] for k in want}
    for r in rows:
        if r.get("u") is None:
            continue
        k = (norm_vol(r.get("book")), int(r["u"]))
        if k in want:
            out[k].append(r)
    return out


def fetch(read, ws: str, pairs: Iterable[tuple], cols: str = "id, book, u, kind, value, level, ts, confirmed, source, batch",
          chunk: int = 50) -> dict[tuple, list[dict]]:
    """``read(sql, params) -> (columns, rows)``（如 HttpBackend.read）。按 u 分块取，再按册过滤。"""
    pairs = [(norm_vol(b), int(u)) for b, u in pairs]
    us = sorted({u for _b, u in pairs})
    got: list[dict] = []
    for i in range(0, len(us), chunk):
        ch = us[i:i + chunk]
        c, rr = read(f"SELECT {cols} FROM text_decision WHERE ws = ? AND u IN ({','.join('?' * len(ch))})", [ws, *ch])
        got += [dict(zip(c, r)) for r in rr]
    return for_cells(got, pairs)
