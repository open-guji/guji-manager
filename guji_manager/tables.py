"""表格（guji-format 12：char v0.9 的 ``kind: table`` 短行、``pages[].tables``、顶层 ``tables``，cord v0.5 的单元格框）。

表格字不走 cv 产物导出这条路（那边的大列号格照旧整类挂起，见 ``table_cols.py``），单独由 ``ops/table_land.py`` 落进 book-text。
本模块两件事，都是纯函数：

- ``merge_pack``：把一份表格包并进书文现行的 char／cord，发 u（同一格按框继承，新格接着 ``u_max`` 往上发，没了的记作废）；
- ``carry_char``／``carry_cord``：换包、落票等重写整册 char／cord 的路，把书文已有的表格原样带过去——新包里没有表格，
  不带就会整张丢掉、u 全记作废。
"""
from __future__ import annotations

import copy

from .table_cols import cell_col, is_table_col

CHAR_V09 = "https://open-guji.org/schema/char/v0.9.json"
CORD_V05 = "https://open-guji.org/schema/cord/v0.5.json"


class TableError(ValueError):
    pass


def is_table(col: dict) -> bool:
    return col.get("kind") == "table"


def has_table(char: dict | None) -> bool:
    return any(pg.get("tables") for pg in (char or {}).get("pages") or [])


def _pages(doc: dict) -> dict[int, dict]:
    return {int(pg["page"]): pg for pg in doc.get("pages") or []}


def _cells(cols: list[dict]) -> list[dict]:
    return [x for c in cols for x in c.get("cells") or []]


def _set_top(char: dict, **kv) -> None:
    """顶层键放在 pages 之前（值为空的去掉）。"""
    rest = {k: v for k, v in char.items() if k not in kv}
    char.clear()
    for k, v in rest.items():
        if k == "pages":
            char.update({a: b for a, b in kv.items() if b not in (None, [])})
        char[k] = v


def _put_tables(columns: list[dict], table_cols: list[dict], last_before: int) -> list[dict]:
    """表格短行插在列号 ≤ ``last_before`` 的正文列之后（版面从右往左）。"""
    i = next((k for k, c in enumerate(columns) if c["col"] > last_before), len(columns))
    return columns[:i] + table_cols + columns[i:]


def _last_before(columns: list[dict]) -> int:
    """现行这一页里，排在表格前（右边）的最后一个正文列号；没有就是 0。"""
    n = 0
    for c in columns:
        if is_table(c):
            return n
        n = max(n, c["col"])
    return n


def _real(cells: list[dict]) -> bool:
    return any(x.get("c") not in ("", "□", "〓", None) for x in cells)


# ── 换包时带过去 ───────────────────────────────────────────────────────────

def carry_char(old: dict | None, new: dict) -> dict[int, bool]:
    """书文现行 ``old`` 的表格带进新包 ``new``（就地改），返回 {带了的页: 是否整页照旧}。没有表格时什么都不动。

    - 新包没有这页，或旧页正文有字而新包这页一格正文都没有：整页用旧的；
    - 新包这页带了不是书文里的表格格：抛 ``TableError``（表格只由 table_land 落，不能让大列号格冲掉已有的表）；
    - 这些 u 若被新包记成「没导出」作废，撤掉那条记录（书文原来就作废的不动）。"""
    if not has_table(old):
        return {}
    done: dict[int, bool] = {}
    npg = _pages(new)
    for n, opg in _pages(old).items():
        if not opg.get("tables"):
            continue
        t_cols = [c for c in opg["columns"] if is_table(c)]
        body = [c for c in opg["columns"] if not is_table(c)]
        pg = npg.get(n)
        n_body = [c for c in (pg or {}).get("columns") or [] if not is_table(c)]
        if pg is None or (_real(_cells(body)) and not _cells(n_body)):
            new["pages"] = sorted([p for p in new["pages"] if int(p["page"]) != n] + [copy.deepcopy(opg)], key=lambda p: int(p["page"]))
            done[n] = True
            continue
        mine = {x["a"] for x in _cells(t_cols)}
        stray = [x["a"] for x in _cells(pg["columns"]) if is_table_col(cell_col(x["a"]) or 0) and x["a"] not in mine]
        if stray:
            raise TableError(f"第 {n} 页书文已有表格，新包又带了别的表格格 {stray[:5]}：表格只用 ops.table_land 落，这份包去掉表格格再换")
        keep = {c["col"] for c in body}
        cols = [c for c in n_body if c.get("cells") or c["col"] in keep or c.get("kind") == "figure"]     # 表格占掉的列号空着
        pg["columns"] = _put_tables(cols, copy.deepcopy(t_cols), _last_before(opg["columns"]))
        pg["tables"] = copy.deepcopy(opg["tables"])
        done[n] = False
    live = {x["u"]: x["a"] for pg in _pages(old).values() for x in _cells([c for c in pg["columns"] if is_table(c)]) if "u" in x}
    clash = [x["a"] for pg in new["pages"] for x in _cells(pg["columns"]) if x.get("u") in live and live[x["u"]] != x["a"]]
    if clash:
        raise TableError(f"新包 {clash[:5]} 的 u 与书文表格字的 u 撞号：身份账没跟上书文的 u_max，先 guji uid advance 再导出")
    was = {r["u"] for r in old.get("u_retired") or []}
    top = {"u_retired": [r for r in new.get("u_retired") or [] if r["u"] not in live or r["u"] in was], "tables": copy.deepcopy(old.get("tables"))}
    if "u_max" in new:
        top = {"u_max": max([int(new["u_max"]), int(old.get("u_max") or 0)]), **top}
    _set_top(new, **top)
    new["$schema"] = CHAR_V09
    return done


def carry_cord(old: dict | None, new: dict, char: dict, pages: dict[int, bool]) -> None:
    """``carry_char`` 带过去的那几页，cord 里表格格的框与单元格框也带过去（就地改 ``new``）。``char`` 是带好表格的新 char。"""
    if not pages or not old:
        return
    opg, cpg = _pages(old), _pages(char)
    for n, whole in pages.items():
        if n not in opg:
            continue
        pg = _pages(new).get(n)
        if whole or pg is None:
            new["pages"] = sorted([p for p in new["pages"] if int(p["page"]) != n] + [copy.deepcopy(opg[n])], key=lambda p: int(p["page"]))
            continue
        _fill_cord_page(pg, cpg[n], {x["a"]: x for x in opg[n]["cells"]}, opg[n].get("tables"))
    new["$schema"] = CORD_V05


def _fill_cord_page(pg: dict, char_page: dict, boxes: dict[str, dict], tables: list[dict] | None) -> None:
    """按 char 这页的读序重排 cord 的格；表格格取 ``boxes``。char 里已没有的列，列框一并去掉。"""
    have = {x["a"]: x for x in pg.get("cells") or []}
    order = [x["a"] for x in _cells(char_page["columns"])]
    table = {x["a"] for x in _cells([c for c in char_page["columns"] if is_table(c)])}
    miss = [a for a in table if a not in boxes]
    if miss:
        raise TableError(f"第 {char_page['page']} 页表格格 {miss[:5]} 在 cord 里没有框")
    src = {**{a: x for a, x in have.items() if a not in table and not is_table_col(cell_col(a) or 0)},
           **{a: copy.deepcopy(boxes[a]) for a in table}}
    pg["cells"] = [src.pop(a) for a in order if a in src] + list(src.values())
    if pg.get("columns"):
        cols = {c["col"] for c in char_page["columns"]}
        pg["columns"] = [c for c in pg["columns"] if c["col"] in cols]
    if tables:
        pg["tables"] = copy.deepcopy(tables)


# ── 表格包并进书文 ─────────────────────────────────────────────────────────

def _center_x(boxes: list[list[float]]) -> float | None:
    if not boxes:
        return None
    return (min(b[0] for b in boxes) + max(b[0] + b[2] for b in boxes)) / 2


def merge_pack(char: dict, cord: dict, pack: dict, pack_cord: dict, floor: int) -> dict:
    """表格包（只含表格页的 char v0.9＋cord v0.5，u 不用给）并进书文现行 char／cord，就地改。返回报告。

    - 表格短行：这页原有的整体换掉；同一格按框（再按字）继承旧 u，新格从 ``max(floor, u_max)`` 往上发，没了的记作废；
    - 同页的正文列：书文这列已有字就保留书文的；书文没有这列、或只有空列，才用包里的（发新 u；
      每格都要有框，缺框的列不收、报在 ``body_nobox``）；
    - 被表格压住的空列去掉，列号空着；
    - 顶层 ``tables`` 按 id 换或加；旧表的块全被包里别的表收走的（一张拆成几张、改 id），旧表去掉，报在 ``tables_dropped``；涉及的页不在包里也不在书文里会在后面的结构校验里报。"""
    from .uid.match import Cell, match_page, xywh_to_box
    if not (pack.get("pages") and any(pg.get("tables") for pg in pack["pages"])):
        raise TableError("包里没有表格页（pages[].tables）")
    for k in ("book_id", "volume"):
        if pack.get(k) != char.get(k):
            raise TableError(f"包的 {k}={pack.get(k)!r} 与书文的 {char.get(k)!r} 不同")
    if "u_max" not in char:
        raise TableError("书文这一册还没有上 u")
    cp, kp, pk = _pages(char), _pages(cord), _pages(pack_cord)
    top = max(int(floor), int(char["u_max"]), *(int(x["u"]) for pg in cp.values() for x in _cells(pg["columns"])),
              *(int(r["u"]) for r in char.get("u_retired") or []), 0)
    first_new = top + 1

    def next_u() -> int:
        nonlocal top
        top += 1
        return top

    rep = {"pages": [], "new": 0, "kept_u": 0, "gone": [], "into": [], "body_added": [], "body_kept": [], "body_nobox": [], "blank_dropped": []}
    retired: list[dict] = []
    for n, ppg in _pages(pack).items():
        if not ppg.get("tables"):
            raise TableError(f"包里第 {n} 页没有表格：包只收有表格的页")
        if n not in cp or n not in kp or n not in pk:
            raise TableError(f"第 {n} 页：书文或包的 cord 里没有这一页")
        pg, kg, qg = cp[n], kp[n], pk[n]
        size = lambda g: (g["canvas"].get("width"), g["canvas"].get("height"))      # noqa: E731
        if size(kg) != size(qg):
            raise TableError(f"第 {n} 页：包的页图 {size(qg)} 与书文的 {size(kg)} 不是同一张，框要换到书文页图的坐标")
        old_t = [c for c in pg["columns"] if is_table(c)]
        lost = {t["tab"] for t in pg.get("tables") or []} - {t["tab"] for t in ppg["tables"]}
        if lost:
            raise TableError(f"第 {n} 页：书文有第 {sorted(lost)} 块表，包里没有（同页的表要一起给）")
        qbox = {x["a"]: x for x in qg["cells"]}
        kbox = {x["a"]: x for x in kg["cells"]}
        new_t = [copy.deepcopy(c) for c in ppg["columns"] if is_table(c)]
        nobox = [x["a"] for x in _cells(new_t) if x["a"] not in qbox]
        if nobox:
            raise TableError(f"第 {n} 页：{nobox[:5]} 在包的 cord 里没有框")

        # u：旧表格格 → 新表格格
        mk = lambda x, bx: Cell(f"v:{x['a']}", xywh_to_box((bx.get(x["a"]) or {}).get("box")), x["c"])      # noqa: E731
        prev = _cells(old_t)
        m = match_page([mk(x, kbox) for x in prev], {f"v:{x['a']}": x["u"] for x in prev}, [mk(x, qbox) for x in _cells(new_t)], next_u)
        for x in _cells(new_t):
            _put_u(x, m.map[f"v:{x['a']}"])
        rep["kept_u"] += len(set(m.map.values()) & {x["u"] for x in prev})
        for r in m.lineage:
            if "into" in r:
                retired.append({"u": r["u"], "into": r["into"]})
                rep["into"].append((r["u"], r["into"]))
            elif r.get("gone"):
                retired.append({"u": r["u"], "gone": True})
                rep["gone"].append(r["u"])

        # 正文列
        body = {c["col"]: c for c in pg["columns"] if not is_table(c)}
        for c in ppg["columns"]:
            if is_table(c):
                continue
            if body.get(c["col"], {}).get("cells"):
                rep["body_kept"].append(f"{n}:{c['col']}")
                continue
            if any(x["a"] not in qbox for x in c["cells"]):
                rep["body_nobox"].append(f"{n}:{c['col']}")
                continue
            c = copy.deepcopy(c)
            for x in _cells([c]):
                _put_u(x, next_u())
                kg["cells"].append(copy.deepcopy(qbox[x["a"]]))
            body[c["col"]] = c
            rep["body_added"].append(f"{n}:{c['col']}")
            if kg.get("columns") and c.get("cells") and all(k["col"] != c["col"] for k in kg["columns"]):
                bs = [qbox[x["a"]]["box"] for x in c["cells"]]
                x0, y0 = min(b[0] for b in bs), min(b[1] for b in bs)
                kg["columns"].append({"col": c["col"], "kind": "body", "box": [x0, y0, max(b[0] + b[2] for b in bs) - x0, max(b[1] + b[3] for b in bs) - y0]})
                kg["columns"].sort(key=lambda k: k["col"])
        # 空列只有被表格压住的才去掉
        kcol = {c["col"]: c["box"] for c in kg.get("columns") or []}
        tb = [t["box"] for t in qg["tables"]]
        for col in [k for k, c in body.items() if not c.get("cells") and c.get("kind") != "figure"]:
            x = _center_x([kcol[col]]) if col in kcol else None
            if x is None or any(b[0] <= x <= b[0] + b[2] for b in tb):
                del body[col]
                rep["blank_dropped"].append(f"{n}:{col}")
        cols = [body[k] for k in sorted(body)]
        tx, before = _center_x(tb), 0
        ab = {x["a"]: x["box"] for x in kg["cells"]}
        for c in cols:
            x = _center_x([ab[y["a"]] for y in c.get("cells") or [] if y["a"] in ab]) or (_center_x([kcol[c["col"]]]) if c["col"] in kcol else None)
            if x is not None and x > tx:
                before = c["col"]
        pg["columns"] = _put_tables(cols, new_t, before)
        pg["tables"] = copy.deepcopy(ppg["tables"])
        _fill_cord_page(kg, pg, qbox, qg["tables"])
        rep["pages"].append(n)

    rep["new"] = top - first_new + 1
    rep["u_new"] = [first_new, top] if rep["new"] else None
    part_keys = lambda t: {(p["page"], p.get("tab", 1)) for p in t["parts"]}      # noqa: E731
    new_ids = {t["id"] for t in pack.get("tables") or []}
    claimed = {k for t in pack.get("tables") or [] for k in part_keys(t)}
    rep["tables_dropped"] = [t["id"] for t in char.get("tables") or [] if t["id"] not in new_ids and part_keys(t) <= claimed]
    ids = {t["id"]: t for t in char.get("tables") or [] if t["id"] not in rep["tables_dropped"]}
    ids.update({t["id"]: copy.deepcopy(t) for t in pack.get("tables") or []})
    tables = sorted(ids.values(), key=lambda t: (t["parts"][0]["page"], t["parts"][0].get("tab", 1)))
    _set_top(char, u_max=max(top, int(char["u_max"])),
             u_retired=sorted([*(char.get("u_retired") or []), *retired], key=lambda r: r["u"]), tables=tables)
    char["$schema"], cord["$schema"] = CHAR_V09, CORD_V05
    rep["tables"] = [t["id"] for t in pack.get("tables") or []]
    return rep


def _put_u(cell: dict, u: int) -> None:
    rest = {k: v for k, v in cell.items() if k not in ("a", "u")}
    a = cell["a"]
    cell.clear()
    cell.update({"a": a, "u": u, **rest})


def put_tabs(punct: dict, char: dict, want: list[dict], odd: list, pages: list[int], source: str = "rule:table-tab") -> tuple[int, int]:
    """这几页的制表符按格内空行现算的 ``want``（``table_check.tabs``）重写进 punct（就地改），返回 (去掉几条, 写了几条)。
    算法拿不准的格（``odd``）里原有的制表符是人加的，照留。"""
    pg = set(pages)
    page_of = lambda a: int(str(a).split(":")[0])      # noqa: E731
    cell_of = {x["a"]: (p["page"], c["tab"], tuple(c["pos"][:2])) for p in char["pages"] for c in p["columns"] if is_table(c) for x in c["cells"]}
    free = set(odd)
    ps = punct.get("punctuations") or []
    keep = [p for p in ps if p.get("kind") != "tab" or page_of(p["anchor"]) not in pg or cell_of.get(p["anchor"]) in free]
    at = {x["a"]: i for i, x in enumerate(y for p in char["pages"] for y in _cells(p["columns"]))}
    add = [{**{k: t[k] for k in ("mark", "kind", "pos", "anchor", "u", "pre_char")}, "source": source} for t in want if page_of(t["anchor"]) in pg]
    rank = lambda p: (at.get(p["anchor"], -1), (p.get("pos") or "after") != "before", {"tab": 1, "break": 2}.get(p.get("kind"), 0))      # noqa: E731
    out = keep
    for t in add:
        i = next((k for k, p in enumerate(out) if rank(p) > rank(t)), len(out))
        out = [*out[:i], t, *out[i:]]
    punct["punctuations"] = out
    if any(p.get("kind") == "tab" for p in out):
        punct["$schema"] = "https://open-guji.org/schema/punct/v0.5.json"
    return len(ps) - len(keep), len(add)


def put_breaks(punct: dict, char: dict, body_added: list[str], source: str = "rule:table-body") -> list[str]:
    """表格页补进的正文列（``body_added``，``页:列``）或表格短行，后面紧跟标题、中间又没有分段符的，在那列末字后补一个。返回补在哪几个锚点。"""
    ps = punct.get("punctuations") or []
    tcols = {f"{p['page']}:{c['col']}" for p in char["pages"] for c in p["columns"] if is_table(c)}
    cells = [(f"{p['page']}:{c['col']}", x) for p in char["pages"] for c in p["columns"] for x in c["cells"]]
    at = {x["a"]: i for i, (_, x) in enumerate(cells)}
    broken = {p["anchor"] for p in ps if p.get("kind") == "break" and (p.get("pos") or "after") == "after"}
    added, out = set(body_added) | tcols, []
    for i in sorted({at[p["anchor"]] for p in ps if p.get("kind") == "heading" and p["anchor"] in at}):
        if not i or cells[i - 1][0] not in added or cells[i - 1][1]["a"] in broken:
            continue
        x = cells[i - 1][1]
        k = next((k for k, p in enumerate(ps) if at.get(p["anchor"], -1) >= i), len(ps))
        ps.insert(k, {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": x["c"], "anchor": x["a"], "source": source, "u": x["u"]})
        out.append(x["a"])
    return out


def put_marks(punct: dict, char: dict, marks: list[dict], source: str = "claude:table-body") -> list[str]:
    """包里给正文列配的标点（``{anchor, mark, pos}``，按读序）落进 punct；表格短行不收，书文里已经点过的列（有任何标点）整列不动。返回落在哪些锚点。"""
    ps = punct.get("punctuations") or []
    cells = {x["a"]: (i, (p, c["col"]), is_table(c), x) for i, (p, c, x) in enumerate((p["page"], c, x) for p in char["pages"] for c in p["columns"] for x in c["cells"])}
    done, out = {cells[p["anchor"]][1] for p in ps if p.get("kind") == "point" and p["anchor"] in cells}, []

    def rank(m: dict) -> tuple[int, int]:
        return (cells[m["anchor"]][0] if m["anchor"] in cells else -1, 0 if m.get("pos") == "before" else 2 if m.get("kind") == "break" else 1)

    for m in marks:
        if m["anchor"] not in cells:
            raise TableError(f"标点对不上字：{m['anchor']}")
        _, col, table, x = cells[m["anchor"]]
        if col in done or table:
            continue
        r = rank(m)
        k = next((k for k, p in enumerate(ps) if rank(p) > r), len(ps))
        ps.insert(k, {"mark": m["mark"], "kind": "point", "pos": m.get("pos") or "after", "pre_char": x["c"], "anchor": m["anchor"], "source": source, "u": x["u"]})
        out.append(m["anchor"])
    return out
