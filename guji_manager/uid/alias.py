"""别名行（``view``，备选切法的 cells_sha → u）里的作废号清理（GM2 12-25，脉经 4:8、5:33 作废重复格后 verify 报「别名行有主行没有的 u」）。

cv 定字步按 (页, cells_sha) 读别名行（``cell_ref(cells_sha=)``→``by_sha``），**不核 u 是否作废**：备选切法状态下的格仍会借到已作废的号，
盖 u／落字／出卡都会用到它。所以作废号要从别名行里一起去掉（去掉后那格在该状态下没有 u，cv 报 UidMissing，不发新号）。
只处理每个 (页, view, for_sha) 最新的那份别名行（旧的已被取代）。追加新行，不改旧行。"""
from __future__ import annotations

import datetime as _dt

from .ledger import Ledger, is_view


def clean_lines(led: Ledger, pages: set[int] | None = None) -> list[tuple[dict, list[int]]]:
    """→ [(新别名行, 去掉的 u 列表)]。"""
    ret = set(led.retired())
    latest: dict[tuple, dict] = {}
    for d in led.lines:
        if is_view(d) and (pages is None or int(d["page"]) in pages):
            latest[(int(d["page"]), d.get("view"), d.get("for_sha"))] = d
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    out = []
    for d in latest.values():
        bad = sorted({int(u) for u in d["map"].values()} & ret)
        if not bad:
            continue
        drop = {k for k, u in d["map"].items() if int(u) in ret}
        n = dict(d)
        n["map"] = {k: u for k, u in d["map"].items() if k not in drop}
        for f in ("boxes", "chars"):
            if isinstance(d.get(f), dict):
                n[f] = {k: v for k, v in d[f].items() if k not in drop}
        n["ts"] = ts
        n["id"] = d["id"].split("-ac")[0] + "-ac" + ts[11:19].replace(":", "")
        n["src"] = "alias-clean"
        out.append((n, bad))
    return out
