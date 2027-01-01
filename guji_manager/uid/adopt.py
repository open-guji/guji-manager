"""`guji uid adopt-book-text`：以 book-text 为准，把书侧发的新 u 和退役补登进身份账（12-22，GM2）。

场景：换包落进 book-text 后又撤回（或书线在 book-text 里直接补格发号），book-text 的 char.json 里有账上没有的 u
（``> u_max`` 或账上既不在现行也不在作废），``u_retired`` 里有账上没记的作废号。以后 land／换包按账发号会撞号、
按账对照会把这些格当新格。本命令把它们登进账：

- **新号**：book-text 里 u 账上没有的格（缺省自动找；或 ``--cell 页:列:格=u`` 点名，必须与 book-text 一致），在该页现行行
  上把这格的 u 改成它，另记 ``{u, new: true, src: "book-text"}``；
- **被顶掉的旧号**：那一格原来的 u 若 book-text 里在同页另一格就跟着挪过去（逐格追到头），若在 book-text 的 ``u_retired`` 里就记
  ``{u, gone: true}`` 退役；两样都不是的一律拒绝，整批不写；
- **退役补账**：book-text ``u_retired`` 里账上没记的 u，仍在账上现行的随该页行一并去掉并记 gone，不在现行的记进册级行（page=0）。

只追加行（每个受影响页一行，必要时一条册级行），不改旧行；默认只试算，写入要 ``--write``；推库另跑
``guji db push --only feedback/uid/<册>.jsonl``。已被占用的 u（在账上现行于别格或已作废）、与 book-text 对不上的格一律拒绝。
"""
from __future__ import annotations

import re
from collections import defaultdict

from .ledger import _CELL, Ledger, make_line

SRC = "adopt-book-text"


def _read_key(k: str):
    x = _CELL.match(k)
    return (int(x["col"]), int(x["slot"]), x["sub"])


def bt_cells(char: dict) -> tuple[dict[int, dict[str, tuple[int, str | None]]], set[int], int]:
    """book-text char.json → ({页: {页:列:格 → (u, 字)}}, 作废号集合, 顶层 u_max)。无 u 的格不算。"""
    cells: dict[int, dict[str, tuple[int, str | None]]] = {}
    for pg in char.get("pages") or []:
        d = {}
        for col in pg.get("columns") or []:
            for x in col.get("cells") or []:
                if isinstance(x.get("u"), int):
                    d[x["a"]] = (x["u"], x.get("c"))
        cells[int(pg["page"])] = d
    retired = {int(x["u"] if isinstance(x, dict) else x) for x in char.get("u_retired") or []}
    return cells, retired, int(char.get("u_max") or 0)


def plan(led: Ledger, char: dict, *, only: dict[str, int] | None = None, pages: set[int] | None = None,
         allow_gone: set[int] | None = None) -> dict:
    """试算。→ {"lines": [要追加的账行], "probs": [拒绝原因], "new": [(格, u)], "gone": [u], "moved": [(u, 到格)], "other_diff": 数}。
    ``only``：点名的 {页:列:格 → u}（缺省自动找 book-text 里账上没有的 u）；``pages``：只看这些页；``allow_gone``：人看过图确认可以退役的号（被顶掉、book-text 里没有去处也没记作废的，如账先发了号而 book-text 另发了号的同格）。"""
    book = led.book
    cells, bt_ret, bt_umax = bt_cells(char)
    u2cell = {u: (p, a) for p, d in cells.items() for a, (u, _) in d.items()}
    cur, ret, umax = led.current(), led.retired(), led.u_max()
    cur_u = {u: k for k, u in cur.items()}
    probs: list[str] = []
    reused: list[tuple[int, str, int]] = []       # 账里已作废、book-text 还在用：(页, 格, u)

    # 1. 要登的新号格
    targets: dict[int, dict[str, int]] = defaultdict(dict)
    if only is not None:
        for a, u in only.items():
            m = re.match(r"^(-?\d+):", a)
            if not m:
                probs.append(f"不是格号（页:列:格）：{a}")
                continue
            p = int(m.group(1))
            got = cells.get(p, {}).get(a)
            if got is None:
                probs.append(f"{a} 不在 book-text 里")
            elif got[0] != u:
                probs.append(f"{a}：book-text 是 u{got[0]}，不是 u{u}")
            else:
                targets[p][a] = u
    else:
        for p, d in cells.items():
            if pages is not None and p not in pages:
                continue
            for a, (u, _) in d.items():
                if u in ret:
                    reused.append((p, a, u))
                    probs.append(f"u{u} 已作废（{ret[u]}），book-text 却把它用在 {a}")
                elif u > umax or u not in cur_u:
                    targets[p][a] = u
    if pages is not None:
        targets = defaultdict(dict, {p: t for p, t in targets.items() if p in pages})
    for p, t in targets.items():
        for a, u in t.items():
            if u in cur_u and cur_u[u] != f"{book}:{a}":
                probs.append(f"u{u} 已被占用：账上现行在 {cur_u[u]}")
            elif u in ret:
                probs.append(f"u{u} 已作废（{ret[u]}），不能再用在 {a}")
    seen_u: dict[int, str] = {}
    for p, t in targets.items():
        for a, u in t.items():
            if u in seen_u:
                probs.append(f"u{u} 同时指给 {seen_u[u]} 和 {a}")
            seen_u[u] = a

    # 2. 要退役补账、账上还现行的号：随所在页处理
    retire_live: dict[int, set[int]] = defaultdict(set)
    retire_free: set[int] = set()
    for u in sorted(bt_ret):
        if u in ret:
            continue
        if u in u2cell:
            probs.append(f"u{u} 在 book-text 的 u_retired 里又出现在格 {u2cell[u][1]}")
        elif u in cur_u:
            p = int(_CELL.match(cur_u[u])["page"])
            if pages is None or p in pages:
                retire_live[p].add(u)
        else:
            retire_free.add(u)

    lines: list[dict] = []
    new_out: list[tuple[str, int]] = []
    moved_out: list[tuple[int, str]] = []
    gone_all: set[int] = set()
    handled_pages = sorted(set(targets) | set(retire_live))
    for p in handled_pages:
        row = led.page(p)
        if row is None:
            probs.append(f"第 {p} 页账上没有行")
            continue
        m = dict(row["map"])
        chars = dict(row.get("chars") or {})
        lin: list[dict] = []
        gone: set[int] = set()
        queue = [(f"{book}:{a}", u, "new") for a, u in sorted(targets.get(p, {}).items())]
        todo_new = {k: u for k, u, _ in queue}
        bad = False
        while queue:
            k, u, kind = queue.pop()
            old = m.get(k)
            if old == u:
                continue
            m[k] = u
            c = cells.get(p, {}).get(k.split(":", 1)[1], (None, None))[1]
            if c and (k in chars or kind != "move"):
                chars[k] = c
            if kind == "new":
                lin.append({"u": u, "new": True, "src": "book-text"})
                new_out.append((k, u))
            else:
                moved_out.append((u, k))
            if old is None or old in todo_new.values():
                continue
            if old in bt_ret or old in (allow_gone or ()):
                gone.add(old)
            elif old in u2cell and u2cell[old][0] == p:
                k2 = f"{book}:{u2cell[old][1]}"
                if m.get(k2) == old:
                    continue
                queue.append((k2, old, "move"))
            else:
                probs.append(f"{k} 原 u{old} 在 book-text 里既不在本页别格、也没作废，不知道去哪：拒绝"
                             f"（账先发、书侧另发了号的同格：查过没有人裁／待审挂在 u{old} 上，就加 --allow-gone {old} 退役；有问题的页整页不写）")
                bad = True
        for u in sorted(retire_live.get(p, ())):
            ks = [k for k, v in m.items() if v == u]
            for k in ks:
                del m[k]
                chars.pop(k, None)
            gone.add(u)
        for u in sorted(gone):
            if u in m.values():
                probs.append(f"u{u} 要退役却仍在第 {p} 页现行格里")
                bad = True
            lin.append({"u": u, "gone": True})
        gone_all |= gone
        if bad:
            continue
        # 新格号要放进读序里
        m = dict(sorted(m.items(), key=lambda kv: _read_key(kv[0])))
        boxes = dict(row.get("boxes") or {})
        boxes = {k: v for k, v in boxes.items() if k in m}
        ch = {k: v for k, v in chars.items() if k in m}
        vals = list(m.values())
        if len(vals) != len(set(vals)):
            probs.append(f"第 {p} 页改完 u 有重复，拒绝")
            continue
        d = make_line(book, p, row.get("cells_sha"), m, boxes=boxes or None, chars=ch or None, lineage=lin,
                      src=SRC, via={"adopt_book_text": len(lin)})
        d["why"] = "以 book-text 为准补登（撤回换包后书侧新号与退役）"
        lines.append(d)
    if retire_free:
        lin = [{"u": u, "gone": True} for u in sorted(retire_free)]
        d = make_line(book, 0, None, {}, lineage=lin, src=SRC, via={"adopt_book_text": len(lin)})
        d["id"] += "-ri" + "-".join(str(x["u"]) for x in lin)[:40]
        d["why"] = "以 book-text 为准补登退役"
        lines.append(d)
        gone_all |= retire_free

    other = 0
    done_cells = {k for k, _ in new_out} | {k for _, k in moved_out}
    for p, d in cells.items():
        row = led.page(p)
        L = row["map"] if row else {}
        for a, (u, _) in d.items():
            k = f"{book}:{a}"
            if k not in done_cells and L.get(k) != u and not (u in targets.get(p, {}).values()):
                other += 1
    if bt_umax < max([u for _, u in new_out], default=0):
        probs.append(f"book-text 顶层 u_max={bt_umax} 小于它自己的 u")
    return {"lines": lines, "probs": probs, "new": new_out, "gone": sorted(gone_all), "moved": moved_out, "other_diff": other, "reused": reused}
