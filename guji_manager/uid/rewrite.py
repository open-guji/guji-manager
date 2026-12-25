"""按 book-text 重写某几页的账行（GM2，12-22，撤回换包后账与书文对不上：同 u 换了格、账里有书文没有的号）。

只动点名的页；每页：书文这页的格号集合必须等于 main 包这页切分的格号集合（不一致的页不写、列出原因），
行 = {格 → 书文的 u}，cells_sha／框取 main 包这页，字取书文；lineage：账里本页有、书文没有的号记 gone，
书文用着的已作废号记 revived（含 into 的），账从没发过的号记 new。不发新号。"""
from __future__ import annotations

from .adopt import bt_cells
from .ledger import _CELL, Ledger, make_line

SRC = "rewrite-book-text"


def _key(k: str):
    x = _CELL.match(k)
    return (int(x["col"]), int(x["slot"]), x["sub"] or "")


def plan(led: Ledger, char: dict, cuts: dict, pages: list[int]) -> dict:
    """cuts: {页: PageCut|None}（main 包切分）。→ {"lines", "probs", "skip": {页: 原因}, "stat": {页: {...}}}"""
    book = led.book
    cells, bt_ret, _ = bt_cells(char)
    cur, ret, umax = led.current(), led.retired(), led.u_max()
    cur_page = {u: int(_CELL.match(k)["page"]) for k, u in cur.items()}
    lines, probs, skip, stat = [], [], {}, {}
    seen_new: dict[int, int] = {}
    for p in pages:
        bt = cells.get(p)
        row = led.page(p)
        cut = cuts.get(p)
        if not bt or row is None:
            skip[p] = "书文没有这页或账没有这页行"
            continue
        if cut is None or cut.stale or not cut.cells_sha:
            skip[p] = "main 包取不到这页切分（或字块不是现行）"
            continue
        want = {f"{book}:{a}" for a in bt}
        have = {c.id for c in cut.cells}
        extra = have - want
        blank_only = bool(extra) and not (want - have) and all(int(_CELL.match(k)["slot"]) < 0 for k in extra if _CELL.match(k))
        if want != have and not blank_only:      # 包多的只是空位格（slot<0：列首尾空座）→ 书文本来就没有这些格，不算不一致（GM2 12-25，后汉书32 p51）
            skip[p] = f"书文格与 main 包切分不一致：书文多 {len(want - have)}、包多 {len(have - want)}（例 {sorted(want - have)[:2]}／{sorted(have - want)[:2]}）"
            continue
        new_map = {f"{book}:{a}": u for a, (u, _) in bt.items()}
        us = list(new_map.values())
        if len(us) != len(set(us)):
            probs.append(f"第 {p} 页书文内有重号")
            continue
        bad = [u for u in us if cur_page.get(u, p) != p and cur_page.get(u) not in pages]
        if bad:
            probs.append(f"第 {p} 页书文的 u {bad[:5]} 现行在账里别页：拒绝")
            continue
        for u in us:
            if u in seen_new:
                probs.append(f"u{u} 同时出现在第 {seen_new[u]} 页和第 {p} 页")
            seen_new[u] = p
        old = dict(row["map"])
        # 账里有、书文没有的号，原址仍是包里的空位格（slot<0）且没被书文占：号留在原址（不退役、不改号），只换框（GM2 12-25，后汉书32 p51）
        keep = {k: u for k, u in old.items() if u not in us and k in have and k not in new_map and (_CELL.match(k) and int(_CELL.match(k)["slot"]) < 0)}
        for k, u in keep.items():
            new_map[k] = u
        us = list(new_map.values())
        lin, gone, rev, newn = [], [], [], []
        for u in sorted(set(old.values()) - set(us)):
            if u not in ret:
                lin.append({"u": u, "gone": True})
                gone.append(u)
        for k, u in sorted(new_map.items(), key=lambda kv: _key(kv[0])):
            if u in ret:
                lin.append({"u": u, "revived": True, "cell": k})
                rev.append(u)
            elif u > umax or (u not in cur_page and u not in ret and u not in old.values()):
                lin.append({"u": u, "new": True, "src": "book-text"})
                newn.append(u)
        m = dict(sorted(new_map.items(), key=lambda kv: _key(kv[0])))
        chars = {f"{book}:{a}": c for a, (u, c) in bt.items() if c}
        d = make_line(book, p, cut.cells_sha, m, boxes={k: v for k, v in (cut.boxes or {}).items() if k in m} or None, chars=chars or None, lineage=lin,
                      src=SRC, via={"rewrite_book_text": 1, "from": row["id"]})
        d["why"] = "撤回换包后按 book-text 重写本页账行（GM2 12-22）"
        lines.append(d)
        moved = sum(1 for k, u in new_map.items() if old.get(k) != u and u in old.values())
        stat[p] = {"书格": len(m), "换格": moved, "号变": sum(1 for k, u in m.items() if old.get(k) != u), "退役": len(gone), "复活": rev, "补登新号": newn, "框变": sum(1 for k in m if (row.get("boxes") or {}).get(k) != (cut.boxes or {}).get(k)), "包空位格忽略": len(extra) if blank_only else 0}
    return {"lines": lines, "probs": probs, "skip": skip, "stat": stat}
