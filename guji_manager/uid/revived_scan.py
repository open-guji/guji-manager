"""作废号被复活的扫描（汉书 41:109 / 41:213，GM2 12-28）：只读，扫一册账里「作废过的号被 advance 拉回、顶掉了更晚发的新号」。

判法（逐页，按账行次序）：某行 R 的谱系记 ``revived`` 的 u，若 ① 更早某行把这个 u 记过 gone；② 那一行或之后到 R 之前，同页有行为同一格发过新号 u'
（lineage ``new``，R 的 ``gone`` 里又有 u'）；就是「复活顶掉了新号」（12-23 换号 → 12-27 同切分重放又拉回）。
另报：R 复活的 u 是人为换掉的（remap-page／rebind／align-page 记过 gone／into）。``current`` = R 仍是该页现行行（还没被后行改回）。
"""
from __future__ import annotations

from .ledger import Ledger


def _human_gone(led: Ledger) -> set[int]:
    out: set[int] = set()
    for d in led.lines:
        if str(d.get("src") or "").split("-alias")[0] in ("remap-page", "rebind", "align-page"):
            for x in d.get("lineage") or []:
                if x.get("gone") or "into" in x:
                    out.add(int(x["u"]))
    return out


def scan(led: Ledger) -> list[dict]:
    rows = [d for d in led.lines if d.get("kind") == "uid_ledger" and not d.get("view") and d.get("map") is not None and d.get("page") is not None]
    by_page: dict[int, list[dict]] = {}
    for d in rows:
        by_page.setdefault(int(d["page"]), []).append(d)
    human = _human_gone(led)
    out: list[dict] = []
    for pg, ls in by_page.items():
        gone_at: dict[int, int] = {}      # u → 最近一次记 gone 的行下标
        new_at: dict[int, int] = {}       # u → 发新号的行下标
        for i, d in enumerate(ls):
            lin = d.get("lineage") or []
            for x in lin:
                if x.get("revived") and not x.get("same_cell_ok"):
                    u = int(x["u"])
                    if u in gone_at:
                        replaced = sorted(int(y["u"]) for y in lin if y.get("gone") and new_at.get(int(y["u"]), -1) >= gone_at[u])
                        if replaced or u in human:
                            cell = next((k for k, v in (d.get("map") or {}).items() if int(v) == u), "")
                            out.append({"book": led.book, "page": pg, "cell": cell, "revived": u, "replaced_new": replaced,
                                        "human_renumbered": u in human, "ts": d.get("ts"), "src": d.get("src"),
                                        "current": d is ls[-1], "same_cell": bool(x.get("same_cell"))})
            for x in lin:
                if x.get("gone"):
                    gone_at[int(x["u"])] = i
                if x.get("new"):
                    new_at[int(x["u"])] = i
    return out
