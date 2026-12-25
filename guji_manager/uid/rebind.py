"""书文用的号被账换成了别的号（账里该格现行是 B，书文里是 A，A 在账里记 gone、没人用）→ 追加一行把原号 A 换回（12-22 GM2，殿本抬头格 85 格）。

只增不改：每个受影响页追加一行（抄该页现行最后一行，cells_sha 不变），该格 map 换成 A，lineage 记 ``{u: A, revived, cell}`` 与 ``{u: B, gone}``。
只换满足全部条件的格（否则列进「不动」并写明原因）：A 在账里记 gone（不是 into）、A 不在书文 ``u_retired``、A 不在账里现行别格、
B 不是书文里任何一格的号（B 只是账里的号，没落过书文）、账行记了该格的字时与书文同字。
撤销误退役（三国志 14 的 2:8、54:8 等）就走它：``guji uid rebind <册>``，缺省只试算，``--write`` 才写，不满足的逐格列「不动」。不发新号；A 回来后账与书文一致。"""
from __future__ import annotations

from .ledger import _CELL, Ledger, is_view, make_line


def plan(led: Ledger, char: dict, pages=None, pending_u: dict | None = None) -> tuple[list[dict], dict]:
    """``pending_u``：{u: 待审卡 id}，开着待审卡的账 u（要被换掉的 B）；有卡的格不动（卡跟 u 走，换回会让卡作废，先把卡改挂再换）。"""
    cur = led.current()
    live = set(cur.values())
    ret = led.retired()
    book_ret = {int(x["u"]) for x in char.get("u_retired") or [] if isinstance(x, dict) and "u" in x}
    cells: dict[int, list[tuple[str, int, str]]] = {}
    book_us: set[int] = set()
    for pg in char.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                if c.get("u") is None:
                    continue
                full = f"{led.book}:{c['a']}"
                m = _CELL.match(full)
                if not m:
                    continue
                cells.setdefault(int(m["page"]), []).append((full, int(c["u"]), c.get("c") or ""))
                book_us.add(int(c["u"]))
    lines: list[dict] = []
    rep = {"换回": [], "不动": []}
    for p in sorted(cells):
        if pages is not None and p not in pages:
            continue
        last = led.page(p)
        if last is None:
            continue
        umap = dict(last["map"])
        lineage: list[dict] = []
        for full, a, ch in cells[p]:
            b = umap.get(full)
            if b is None or int(b) == a:
                continue
            why = None
            if a in live:
                why = f"u{a} 在账里现行别处（{led.cell_of(a)}）"
            elif a in book_ret:
                why = f"u{a} 在书文 u_retired 里（作废号不复活）"
            elif a not in ret:
                why = f"u{a} 账里没记作废"
            elif "into" in ret[a]:
                why = f"u{a} 账里是并入 u{ret[a]['into']}，不是 gone"
            elif int(b) in book_us:
                why = f"账里该格的 u{b} 书文别处在用"
            elif pending_u and int(b) in pending_u:
                why = f"账里该格的 u{b} 挂着待审卡 {pending_u[int(b)]}，换回会让卡作废（卡要跟着 u 走，先改卡再换）"
            elif ch and (last.get("chars") or {}).get(full) and (last.get("chars") or {})[full] != ch:
                why = f"字不同：账行记「{last['chars'][full]}」，书文「{ch}」（撤销误退役只收格、字都没变的）"
            if why:
                rep["不动"].append({"cell": full, "书u": a, "账u": int(b), "字": ch, "why": why})
                continue
            umap[full] = a
            lineage += [{"u": a, "revived": True, "cell": full}, {"u": int(b), "gone": True}]
            rep["换回"].append({"cell": full, "书u": a, "账u": int(b), "字": ch})
        if lineage:
            lines.append(make_line(led.book, p, last.get("cells_sha"), umap, boxes=last.get("boxes"), chars=last.get("chars"),
                                   lineage=lineage, src="rebind",
                                   via={"rebind": len(lineage) // 2, "from": last["id"]}))
            # 别名行（有备选切法列的页，alt-view）的 u 必须都是同页主行在用的：主行 B→A 后，别名行里的 B 也要同次换成 A
            # （三国志 9:104:1:8，verify 报「别名行有主行没有的 u」，WYG 12-25）
            sw = {}
            for x_old, x_new in zip([x for x in lineage if x.get("gone")], [x for x in lineage if x.get("revived")]):
                sw[int(x_old["u"])] = int(x_new["u"])
            seen_view = set()
            for d in reversed(led.lines):
                if not is_view(d) or int(d["page"]) != p or d.get("for_sha") != last.get("cells_sha"):
                    continue
                if d.get("view") in seen_view:
                    continue                         # 同种别名行取最新一行
                seen_view.add(d.get("view"))
                if not any(int(v) in sw for v in (d.get("map") or {}).values()):
                    continue
                nm = {k: sw.get(int(v), int(v)) for k, v in d["map"].items()}
                nd = make_line(led.book, p, d.get("cells_sha"), nm, boxes=d.get("boxes"), via=d.get("via"), src="alt-view")
                nd["view"] = d["view"]
                nd["for_sha"] = d["for_sha"]
                nd["id"] = nd["id"] + "-" + str(d["view"])
                lines.append(nd)
    return lines, rep
