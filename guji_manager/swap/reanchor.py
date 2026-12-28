"""换页后专名锚点按字重找（GM3 12-28，汉书线需求：28 第2页「班固」「衡山」，同类 23:5、29:2、18:92）。

背景：``booktext.reanchor_by_u`` 只认两端 u 都还在新 char 里的专名；换页后旧格并掉／删掉、字换了新 u，锚点就断，
swap 的 bump entity 报「锚点对不上、u_start 在新 char 里没有」。cell-map（rows）里旧 u→新 u 能对上的，由 remap／reanchor_by_u 先处理；
这里只管剩下的，按专名文字在新页重找，**从严**：

* 只在换掉的页（rows 里该页有 删／新增／改号 的格）、专名两端在同一页；
* 旧页里这个专名文字只出现一次，新页里也只出现一次（同页同名多处、字数变了＝不挂）；
* 前后各一格的字，旧新至少一侧相同（两侧都有时）；
* 命中的新格不在停落名单上（``stop_check(新u)`` 返回原因就不挂）。

挂上：anchor、u_start、u_end 都换成新格的；text 不改。没挂上的不动、不丢：返回 skipped（专名号、字、原因），由调用方写清单给书线。
标点：``reanchor_punct_by_context`` 用校验字前两格＋校验字＋后一格四字窗口，同样旧页、新页都唯一才挂。"""
from __future__ import annotations

import re

PLACE = frozenset("□〓▣")


def _page(a) -> int | None:
    m = re.match(r"(-?\d+):", str(a or ""))
    return int(m.group(1)) if m else None


def _flat(char: dict) -> dict[int, list[tuple[str, dict]]]:
    out: dict[int, list[tuple[str, dict]]] = {}
    for pg in char.get("pages") or []:
        for col in pg.get("columns") or []:
            for x in col.get("cells") or []:
                a = x.get("a")
                if isinstance(a, str) and _page(a) is not None:
                    out.setdefault(_page(a), []).append((a, x))
    return out


def changed_pages(rows: list[dict]) -> set[int]:
    """对照表里有 删／新增／改号 的页（旧址或新址所在页）。"""
    ps: set[int] = set()
    for r in rows or []:
        if r.get("kind") in ("同格",):
            continue
        for k in ("old", "new"):
            p = _page(r.get(k))
            if p is not None:
                ps.add(p)
    return ps


def _runs(cells: list[tuple[str, dict]], text: str) -> list[int]:
    """页内按读序连续拼出 text 的起点下标（占位符格不参与）。"""
    chars = [x.get("c") or "" for _a, x in cells]
    n, out = len(text), []
    for i in range(len(chars) - n + 1):
        seg = chars[i:i + n]
        if all(len(c) == 1 and c not in PLACE for c in seg) and "".join(seg) == text:
            out.append(i)
    return out


def col_height(cells: list[tuple[str, dict]]) -> int:
    """页内最长一列的格数（位置窗口用）；读不出按 20。"""
    cnt: dict[str, int] = {}
    for a, _x in cells:
        m = re.match(r"-?\d+:(-?\d+):", a)
        if m:
            cnt[m.group(1)] = cnt.get(m.group(1), 0) + 1
    return max(cnt.values()) if cnt else 20


def whole_volume(rows: list[dict], new_char: dict) -> bool:
    """整册换包（新 char 的页全都算换过）：不走按字重找（GM4 12-28：每页都走这条，等于全册放宽）。"""
    pg = set(_flat(new_char))
    return bool(pg) and pg <= changed_pages(rows)


def _nb(chars: list[str], i: int, j: int) -> tuple[str | None, str | None]:
    return (chars[i - 1] if i > 0 else None, chars[j + 1] if j + 1 < len(chars) else None)


def _fits(e: dict, new_flat: dict[int, list[tuple[str, dict]]]) -> bool:
    """专名锚点在新 char 里读得出同样的字（含跨页：首页从起点读到页尾，接着读到末页的终点）。"""
    anc = e.get("anchor") or {}
    ps, pe = _page(anc.get("start")), _page(anc.get("end"))
    if ps is None or pe is None or pe < ps:
        return False
    seq: list[tuple[str, dict]] = []
    for pg in range(ps, pe + 1):
        if pg not in new_flat and ps != pe:
            return False
        seq.extend(new_flat.get(pg) or [])
    idx = {a: i for i, (a, _x) in enumerate(seq)}
    if anc.get("start") not in idx or anc.get("end") not in idx:
        return False
    i, j = idx[anc["start"]], idx[anc["end"]]
    return j >= i and "".join(x.get("c") or "" for _a, x in seq[i:j + 1]) == (e.get("text") or "")


def reanchor_entity_by_text(entity_doc: dict | None, old_char: dict, new_char: dict, rows: list[dict],
                            stop_check=None) -> tuple[list[dict], list[tuple[str, str, str, str]]]:
    """返回 (已挂清单 [{id,text,old,new,old_u,new_u}], 没挂的 [(专名号, 字, 旧锚, 原因)])。就地改 entity_doc。
    整册换包（whole_volume）由调用方先判，不进这里。"""
    done: list[dict] = []
    skipped: list[tuple[str, str, str, str]] = []
    if not entity_doc:
        return done, skipped
    new_flat, old_flat, pages = _flat(new_char), _flat(old_char), changed_pages(rows)
    for e in entity_doc.get("entities") or []:
        if _fits(e, new_flat):
            continue
        eid, txt, anc = str(e.get("id")), e.get("text") or "", e.get("anchor") or {}
        old_a = f"{anc.get('start')}–{anc.get('end')}"

        def skip(why: str):
            skipped.append((eid, txt, old_a, why))
        ps, pe = _page(anc.get("start")), _page(anc.get("end"))
        if not txt or ps is None or pe is None:
            skip("专名锚点不全，不按字重找")
            continue
        if ps != pe:
            if ps in pages or pe in pages:        # 跨页专名：两页都没换时原样没事（上面已判读得出就不进这里）；有一页换了又读不出，才列给书线
                skip("专名跨页且其中一页被换掉，不按字重找，要书线看")
            continue
        if ps not in pages:
            skip(f"第 {ps} 页不在换掉的页里，不按字重找")
            continue
        if any(c in PLACE for c in txt):
            skip("专名里有占位符，不按字重找")
            continue
        new_cells, old_cells = new_flat.get(ps) or [], old_flat.get(ps) or []
        n_new, n_old = _runs(new_cells, txt), _runs(old_cells, txt)
        if len(n_old) != 1:
            skip(f"旧页上「{txt}」出现 {len(n_old)} 次（要恰一次）")
            continue
        if len(n_new) != 1:
            skip(f"新页上「{txt}」出现 {len(n_new)} 次（要恰一次）：同页同名多处或字变了")
            continue
        io, i = n_old[0], n_new[0]
        ob, oa = _nb([x.get("c") or "" for _a, x in old_cells], io, io + len(txt) - 1)
        nb, na = _nb([x.get("c") or "" for _a, x in new_cells], i, i + len(txt) - 1)
        # 前后文：两侧都有就两侧都要相同；单侧只在专名位于页首／页尾（旧页那侧没有邻格）时放行，且新页同侧也要是页首／页尾
        if ob is None and oa is None:
            skip("整页只有这个专名，没有前后文可核")
            continue
        okb = (nb is None) if ob is None else (nb == ob)
        oka = (na is None) if oa is None else (na == oa)
        if not (okb and oka):
            skip(f"前后文不一致（旧「{ob or '页首'}…{oa or '页尾'}」新「{nb or '页首'}…{na or '页尾'}」）")
            continue
        win = 2 * col_height(new_cells)
        if abs(i - io) > win:
            skip(f"位置相差 {abs(i - io)} 格，超过窗口 {win}（两倍列高）")
            continue
        hit = new_cells[i:i + len(txt)]
        us = [x.get("u") for _a, x in hit]
        if any(u is None for u in us):
            skip("新格没有 u")
            continue
        if stop_check:
            why = next((w for u in us if (w := stop_check(u))), None)
            if why:
                skip(f"落在停落名单上（{why}）")
                continue
        old_u = f"{e.get('u_start')}–{e.get('u_end')}"
        e["anchor"] = {"start": hit[0][0], "end": hit[-1][0]}
        e["u_start"], e["u_end"] = us[0], us[-1]
        done.append(dict(id=eid, text=txt, old=old_a, new=f"{hit[0][0]}–{hit[-1][0]}",
                         old_u=old_u, new_u=f"{us[0]}–{us[-1]}"))
    return done, skipped


def reanchor_punct_by_context(punct_doc: dict | None, old_char: dict, new_char: dict, rows: list[dict],
                              stop_check=None) -> tuple[list[dict], list[tuple[str, str, str, str]]]:
    """标点的校验字（pre_char）所在格已不是新页上同字时：取旧页里校验字前两格＋校验字＋后一格的窗口，
    在旧页、新页都只出现一次才把标点挂到新页那一格（anchor、u 一起换）。返回 (已挂, [(条目号, 校验字, 旧锚, 原因)])。"""
    done: list[dict] = []
    skipped: list[tuple[str, str, str, str]] = []
    if not punct_doc:
        return done, skipped
    new_flat, old_flat, pages = _flat(new_char), _flat(old_char), changed_pages(rows)
    new_slot = {a: x for cs in new_flat.values() for a, x in cs}
    for k, p in enumerate(punct_doc.get("punctuations") or []):
        a, pc = p.get("anchor"), p.get("pre_char")
        if not a or not pc or pc in PLACE:
            continue
        x = new_slot.get(a)
        if x is not None and x.get("c") == pc:
            continue
        pg = _page(a)
        tag = str(p.get("id") or f"#{k}")
        if pg is None or pg not in pages:
            continue          # 没换的页上对不上的标点原来就在 left 清单里，这里不重复列
        oc = old_flat.get(pg) or []
        oi = [i for i, (aa, _x) in enumerate(oc) if aa == a]
        if not oi or (oc[oi[0]][1].get("c") or "") != pc:
            skipped.append((tag, pc, a, "旧页上读不到这格或校验字对不上"))
            continue
        oi = oi[0]
        och = [(_x.get("c") or "") for _a, _x in oc]
        lo, hi = max(0, oi - 2), min(len(och), oi + 2)
        win = och[lo:hi]
        if len(win) < 3 or any(c in PLACE or len(c) != 1 for c in win):
            skipped.append((tag, pc, a, "上下文窗口太短或含占位符"))
            continue
        pos_in = oi - lo
        text = "".join(win)

        def occ(cells):
            ch = [(_x.get("c") or "") for _a, _x in cells]
            return [i for i in range(len(ch) - len(win) + 1) if "".join(ch[i:i + len(win)]) == text]
        o_hits, n_hits = occ(oc), occ(new_flat.get(pg) or [])
        if len(o_hits) != 1 or len(n_hits) != 1:
            skipped.append((tag, pc, a, f"窗口「{text}」旧页 {len(o_hits)} 次、新页 {len(n_hits)} 次（要各恰一次）"))
            continue
        na, nx = (new_flat[pg])[n_hits[0] + pos_in]
        if nx.get("u") is None:
            skipped.append((tag, pc, a, "新格没有 u"))
            continue
        if stop_check and (why := stop_check(nx["u"])):
            skipped.append((tag, pc, a, f"落在停落名单上（{why}）"))
            continue
        if abs(n_hits[0] - lo) > 2 * col_height(new_flat[pg]):
            skipped.append((tag, pc, a, "位置相差超过窗口（两倍列高）"))
            continue
        done.append(dict(id=tag, text=pc, old=a, new=na, old_u=str(p.get("u")), new_u=str(nx["u"])))
        p["anchor"], p["u"] = na, nx["u"]
    return done, skipped
