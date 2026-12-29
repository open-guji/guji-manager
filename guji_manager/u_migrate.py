"""存量迁移提案：给一册已有的裁定、人裁、待审条目配上字格永久编号 u（T2，设计稿已删、见 git 历史；现行见 doc/参考/字格身份账.md）。

**只出提案和清单，不写库**。真写（追加事件、推库）放在试点那一步，问过 Sheldon 再做。

口径（总方案「T2」一节、GM4 意见⑤）：

- **裁定**（每格最新一条，没有 u 的）：
  - 直接迁：裁定记的 `cells_sha`（格锚点，#899 回填）＝账上该页某一行的 `cells_sha`，u 取那一行的 map；
  - 宽松证明：没记 `cells_sha` 或对不上时，用账上该页**现行**切分的字（账行 `chars`）核裁定窗口——
    格号前后各 2 字与裁定 `ctx.left` 末 2 字、`ctx.right` 首 2 字比（逐字按本书归一表 `charnorm.same`；页首页尾只比账行有字的一侧）：
    **两侧都同**，或**一侧同且裁定字＝账上这格的字**（manager 拿不到候选，用现行文本的字代替 cv 的「字在候选」），过了取现行 u；
    裁定没记窗口（`ctx` 空，src-2 私用码记录等）：裁定字＝账上字迁（字同）；没字可比且账上各行这格同一个 u 迁（各版同格）；其余清单；
  - 其余进清单（理由：账上没这一页／格号不在账里／窗口对不上／账行没记字）。
- **人裁**（每格最新一条算人裁的 confirm，`anchor` 没 u 的）：锚里 `cells_sha` 主段＝账上某行主段就取那行的 u（锚同切分）；
  否则人裁字（`shape` 字形或 `reading` 读作，任一）＝账上这格的字（按归一表）就迁；账上记的是文本字，「巳」形读「已」的要比 reading；
  没字可比时账上该页各行这格都是同一个 u（各版同格）也迁；其余进清单。
  （人裁的 `anchor.bbox` 是 `raw_page_px@top-right` 右上原点、图源也可能换过，和账里 cord 框不在一个坐标系，不拿来比。）
- **待审条目**：条目格号在账上该页现行 map 里 → 补 u（同 `reconcile(us=…)`）；不在 → 清单。

守恒：每类 `迁前 = 迁出 + 没迁`，对不上直接抛错。

真写（`apply`，`guji uid migrate-plan --write`）只追加：裁定、人裁各抄一条带 u 的新事件（id、批次名加 `~u`，
**ts、seq 不变**，同 `feedback/cell_migrate` 的 `~q` 做法，「后到覆盖」次序不变、内容只多 u）；裁定过 cv 写前校验，
过不了的（旧提示词版本，seed_admit 本来就不认）不抄、记下；待审条目追加一版补 `u`（op=u）。原事件不动。
"""
from __future__ import annotations

import re

import json
from collections import Counter
from pathlib import Path

from .uid.ledger import Ledger
from . import human_legacy


def _page_of(cell: str) -> int | None:
    try:
        return int(cell.split(":")[1])
    except (IndexError, ValueError):
        return None


def _window(line: dict, cell: str, n: int = 2) -> tuple[str, str] | None:
    """账行里这一格前后各 n 字（同页读序，账行 map 的键按读序）；账行没记字 → None。"""
    chars = line.get("chars") or {}
    if not chars:
        return None
    keys = list(line["map"])
    try:
        i = keys.index(cell)
    except ValueError:
        return None
    left = "".join(chars.get(k, "") for k in keys[max(0, i - n):i])
    right = "".join(chars.get(k, "") for k in keys[i + 1:i + 1 + n])
    return left, right


def _eq(a: str, b: str, same) -> bool:
    return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))


def plan_rulings(led: Ledger, rulings: list[dict], same=None) -> tuple[list[dict], list[dict]]:
    """rulings：本册每格最新一条裁定 payload（带 `cell`）。→ (迁出 [{cell, u, how, payload}], 清单 [{类别, 键, 理由}])。"""
    same = same or (lambda a, b: a == b)
    out, left = [], []
    for p in rulings:
        cell = p.get("cell") or ""
        if "u" in p:
            continue
        pg = _page_of(cell)
        cur = led.page(pg) if pg is not None else None
        if cur is None:
            left.append({"类别": "裁定", "键": cell, "理由": "账上没有这一页"})
            continue
        sha = p.get("cells_sha")
        hit = led.by_sha(pg, sha) if sha else None
        if hit is not None and cell in hit["map"]:
            u = int(hit["map"][cell])
            if led.cell_of(u) is None:
                left.append({"类别": "裁定", "键": cell, "理由": f"切分对上了，但 u{u} 已作废"})
                continue
            out.append({"cell": cell, "u": u, "how": "直接", "payload": {**p, "u": u}})
            continue
        if cell not in cur["map"]:
            left.append({"类别": "裁定", "键": cell, "理由": "格号不在现行账里"})
            continue
        w = _window(cur, cell)
        if w is None:
            left.append({"类别": "裁定", "键": cell, "理由": "账行没记字，核不了窗口"})
            continue
        ctx = p.get("ctx") if isinstance(p.get("ctx"), dict) else {}
        if not (ctx.get("left") or ctx.get("right")):
            # 没记窗口（src-2 私用码记录等）：裁定字＝账上字就迁；没字可比时账上该页各行这格都是同一个 u 也迁
            have = (cur.get("chars") or {}).get(cell, "")
            mine = p.get("char") or ""
            u = int(cur["map"][cell])
            if mine and have:
                if same(mine, have):
                    out.append({"cell": cell, "u": u, "how": "字同", "payload": {**p, "u": u}})
                else:
                    left.append({"类别": "裁定", "键": cell, "理由": f"没记窗口，裁定「{mine}」，账上这格是「{have}」"})
                continue
            if all(cell in d["map"] and int(d["map"][cell]) == u for d in led.lines if int(d["page"]) == pg):
                out.append({"cell": cell, "u": u, "how": "各版同格", "payload": {**p, "u": u}})
            else:
                left.append({"类别": "裁定", "键": cell, "理由": "没记窗口、没字可比，且这格重切过"})
            continue
        l2, r2 = (ctx.get("left") or "")[-2:], (ctx.get("right") or "")[:2]
        wl, wr = w[0][-2:], w[1][:2]
        # 页首／页尾账行这一侧不满 2 字（裁定窗口跨页）：只比账行有的那几个字；没字可比的一侧不算
        lok = _eq(l2[-len(wl):], wl, same) if wl else None
        rok = _eq(r2[:len(wr)], wr, same) if wr else None
        sides = [x for x in (lok, rok) if x is not None]
        char_ok = same(p.get("char") or "", (cur.get("chars") or {}).get(cell, ""))
        if sides and (all(sides) or (any(sides) and char_ok)):
            u = int(cur["map"][cell])
            out.append({"cell": cell, "u": u, "how": "宽松", "payload": {**p, "u": u}})
        else:
            left.append({"类别": "裁定", "键": cell,
                         "理由": f"窗口对不上（裁定 {l2}｜{r2}，现行 {w[0][-2:]}｜{w[1][:2]}）"})
    return out, left


def _sha_head(sha) -> str | None:
    """格锚 cells_sha 取主段：裁定、账行是 `行切分+…` 字符串，人裁锚是 {"row_segment": …} 字典。"""
    if isinstance(sha, dict):
        sha = sha.get("row_segment") or next(iter(sha.values()), None)
    return str(sha).split("+")[0] if sha else None


def plan_human(led: Ledger, humans: list[dict], same=None) -> tuple[list[dict], list[dict]]:
    """humans：本册每格最新一条人裁 {id, cell, shape?, reading?, cells_sha?, u?}。→ (迁出 [{id, cell, u, how}], 清单)。

    次序：① 锚里的 cells_sha 主段＝账上该页某一行的主段，且格在那一行 → 取那一行的 u（还没作废）；
    ② 人裁字（字形或读作，按归一表）＝账上字 → 迁；不等 → 清单；③ 没字可比时，账上该页各行这格都是同一个 u → 迁；④ 其余清单。"""
    same = same or (lambda a, b: a == b)
    from .u_exclude import why_excluded
    out, left = [], []
    for h in humans:
        if h.get("u") is not None:
            continue
        cell = h["cell"]
        ex = why_excluded(h)
        if ex:                                 # u 回填排除名单：不迁、不救（没有 _h），收尾也不作废、不转待审
            left.append({"类别": "人裁", "键": cell, "理由": f"u 回填排除名单 {ex}", "_why": "u_exclude"})
            continue
        pg = _page_of(cell)
        cur = led.page(pg) if pg is not None else None
        if cur is None or cell not in cur["map"]:
            left.append({"类别": "人裁", "键": cell, "理由": "格号不在现行账里", "_h": h, "_why": "not_in_ledger"})
            continue
        u = int(cur["map"][cell])
        head = _sha_head(h.get("cells_sha"))
        if head:
            hit = None
            for d in led.lines:
                if int(d["page"]) == pg and _sha_head(d.get("cells_sha")) == head and cell in d["map"]:
                    hit = d
            if hit is not None:
                hu = int(hit["map"][cell])
                if led.cell_of(hu) is not None:
                    out.append({"id": h["id"], "cell": cell, "u": hu, "how": "锚同切分"})
                    continue
        have = (cur.get("chars") or {}).get(cell, "")
        mine = [x for x in (h.get("shape"), h.get("reading")) if x]
        if mine and have:
            if any(same(x, have) for x in mine):
                out.append({"id": h["id"], "cell": cell, "u": u, "how": "字同"})
            else:
                left.append({"类别": "人裁", "键": cell, "理由": f"人裁「{'／'.join(dict.fromkeys(mine))}」，账上这格是「{have}」",
                             "_h": h, "_why": "char_diff"})
            continue
        lines = [d for d in led.lines if int(d["page"]) == pg]
        if all(cell in d["map"] and int(d["map"][cell]) == u for d in lines):
            out.append({"id": h["id"], "cell": cell, "u": u, "how": "各版同格"})
            continue
        left.append({"类别": "人裁", "键": cell, "理由": "没字可比，且这格重切过", "_h": h, "_why": "no_char_recut"})
    return out, left


def plan_items(led: Ledger, items: list[dict]) -> tuple[list[dict], list[dict]]:
    """items：待审条目（各 id 的现行版本，`cell` 不带册前缀）。→ (迁出 [{id, cell, u}], 清单)。"""
    cur = led.u_map()
    out, left = [], []
    for r in items:
        if r.get("u") is not None:
            continue
        if r["cell"] in cur:
            out.append({"id": r["id"], "cell": r["cell"], "u": cur[r["cell"]], **({"_file": r["_file"]} if "_file" in r else {})})
        else:
            left.append({"类别": "待审条目", "键": f"{r['id']}（{r['cell']}）", "理由": "格号不在现行账里",
                         "_id": r["id"], "_file": r.get("_file")})
    return out, left


def plan(led: Ledger, *, rulings: list[dict] = (), humans: list[dict] = (), items: list[dict] = (), same=None) -> dict:
    """→ {rulings, human, items, 清单, 守恒}；守恒不过就抛错。``same``：同字判定（`charnorm.load_norm(册).same`）。"""
    res: dict = {"清单": []}
    cons = {}
    for name, fn, src, has_u in (("rulings", plan_rulings, rulings, lambda x: "u" in x),
                                 ("human", plan_human, humans, lambda x: x.get("u") is not None),
                                 ("items", plan_items, items, lambda x: x.get("u") is not None)):
        todo = [x for x in src if not has_u(x)]
        got, left = fn(led, list(src), same) if fn is not plan_items else fn(led, list(src))
        res[name] = got
        res["清单"] += left
        cons[name] = {"迁前": len(todo), "迁出": len(got), "没迁": len(left)}
        if len(todo) != len(got) + len(left):
            raise AssertionError(f"{name} 不守恒：{cons[name]}")
    res["守恒"] = cons
    res["迁出方式"] = dict(Counter(x["how"] for x in res["rulings"]))
    res["人裁迁出方式"] = dict(Counter(x["how"] for x in res["human"]))
    return res


SUFFIX = "~u"


def vol_aliases(book: str) -> tuple[str, ...]:
    """账名（册）在事件格号里出现过的别名：``1``／``01``／``001``／``vol01``／``v1`` 是同一册（GM4 12-05 盘点：
    朱楓林集、脉经事件写 ``01:``、账叫 ``1``；殿本事件写 ``vol01:``、账叫 ``01``）。账名本身排第一。非数字册名只认原名。

    只给网站票的册号（``land_web``，网站册号是 3 位数字）用；事件格号的册段一律走 ``prefix_books``（按册 yaml）。"""
    m = re.fullmatch(r"(?:vol|v)?0*(\d+)", str(book))
    if not m:
        return (str(book),)
    n = m.group(1)
    return tuple(dict.fromkeys([str(book), n, n.zfill(2), n.zfill(3), "vol" + n.zfill(2), "vol" + n.zfill(3), "v" + n]))


def books_table(fb: Path) -> list[tuple[str, list[str]]]:
    """数据目录 ``books/*.yaml`` 的 [(现名, yaml aliases)]——册名认法的真源（与 cv 读事件换名 ``core.volume_alias``、
    交单核册名 ``jobs.book_check`` 同一张表）。``fb`` 是 ``feedback/`` 目录；找不到 ``books/`` 给空表。"""
    from ._cv import alias_map, sibling_books_dir
    d = sibling_books_dir(Path(fb))
    if d is None or not Path(d).is_dir():
        return []
    amap = alias_map(d)
    return [(p.stem, sorted(a for a, n in amap.items() if n == p.stem)) for p in sorted(Path(d).glob("*.yaml"))]


def prefix_books(prefixes, table: list[tuple[str, list[str]]]) -> dict[str, str]:
    """事件格号里出现过的册段 → 现册名（GM2 12-05 审 #1878）。口径＝``jobs.book_check.resolve_name``：
    ⓪ 写在某册 yaml 的 ``aliases`` 里 → 那一册（与 cv 读事件换名一致：旧名册 yaml 还在也换）；
    ① 本身就是某册 yaml 的名字 → 就是它（**同数值的另一册也在、又没写 aliases 时不并**：脉经 ``books/02.yaml`` 与 ``books/2.yaml`` 并存，
    02 的 11-18 人裁是旧跑次的格号，cv 也不把它读进 2）；② 写在某册 yaml 的 ``aliases`` 里 → 那一册（殿本 vol01→01、
    朱楓林集／脉经 01→1、北行 bxgb→1）；③ 纯数字、与恰好一册按数值相等 → 那一册；④ 都不是原样。没有 books 表原样。"""
    from .jobs.book_check import resolve_name
    alias = {a: n for n, al in table for a in (al or [])}
    out = {}
    for v in prefixes:
        v = str(v)
        # 写进某册 aliases 的旧名先认（同 cv 读事件换名：旧名册的 yaml 还留着也换，12-05 MJ 问脉经 02.yaml）
        name = alias.get(v) or (resolve_name(v, table)[0] if table else None)
        out[v] = name or v
    return out


def coexist_names(table: list[tuple[str, list[str]]]) -> list[list[str]]:
    """册 yaml 名数值相同（02 与 2）而互不写 aliases 的各组（数值判法只在 cv ``same_number``）。
    只看册表、不看事件，所以交单前（``guji job precheck``）也能查：这种两册 cv 不会互读事件（#1865/#1881/#1884/#1920）。"""
    from ._cv import same_number
    groups: list[list[str]] = []
    for n in sorted(n for n, _ in table if n.isdigit()):
        for g in groups:
            if same_number(g[0], n):
                g.append(n)
                break
        else:
            groups.append([n])
    amap = {n: set(al or []) for n, al in table}
    return [g for g in groups if len(g) > 1
            and not any(b in amap[a] or a in amap[b] for a in g for b in g if a != b)]


def vol_conflicts(table: list[tuple[str, list[str]]], prefixes) -> dict[str, list]:
    """册名并存／悬空检查（GM2 12-06，只报）：
    ``coexist``：两个册 yaml 数值相同（02 与 2）而互不写 aliases——cv 不会把其中一个的事件读进另一个，
    迁人裁、认册前要人定是不是同一册；``orphan``：事件格号册段在 books 表里既不是册名也不是任何 aliases
    （册 yaml 没了、或册名写错）。没有 books 表（空）不查。"""
    if not table:
        return {"coexist": [], "orphan": []}
    names = {n for n, _ in table}
    alias = {a for _, al in table for a in (al or [])}
    coexist = coexist_names(table)
    orphan = sorted(str(v) for v in prefixes if str(v) not in names and str(v) not in alias)
    return {"coexist": coexist, "orphan": orphan}


def vol_check(table: list[tuple[str, list[str]]], prefix_counts: dict[str, int], ledger_names=()) -> dict[str, list]:
    """册名一致性总检（``guji uid check-vol``，GM2 12-06）：在 ``vol_conflicts``（并存／悬空）之上再查两件事——

    ``diff``：同一个事件册段，manager 认作的册（``prefix_books``，含「纯数字按数值等于唯一一册」）和 cv 读事件换名
    （``core.volume_alias``，只认册 yaml 的 aliases）认作的册不一样——典型是只有 ``2.yaml`` 又没写 aliases 时 manager 把 ``02:`` 并进 2、
    cv 不并（#1920 之前的事故）；``ledger_no_yaml``：有身份账而没有同名册 yaml（账名对不上册表）。
    返回各项的清单（元素是可直接打印的字符串）；没有 books 表（空）时只查账名以外的项＝全空。"""
    out = vol_conflicts(table, set(prefix_counts))
    out["coexist"] = [" ≡ ".join(g) for g in out["coexist"]]
    out["orphan"] = [f"{v}（{prefix_counts.get(v, 0)} 条事件）" for v in out["orphan"]]
    alias = {a: n for n, al in table for a in (al or [])}
    mine = prefix_books(prefix_counts, table)
    out["diff"] = [f"{v}：manager 认作 {mine[v]}，cv 读作 {alias.get(v, v)}（{prefix_counts[v]} 条事件）"
                   for v in sorted(prefix_counts) if table and mine[v] != alias.get(v, v)]
    names = {n for n, _ in table}
    out["ledger_no_yaml"] = [b for b in ledger_names if table and b not in names]
    return out


def alias_pre(book: str, pmap: dict[str, str] | None = None) -> tuple[str, ...]:
    """``str.startswith`` 用的前缀组：账名本身，加 ``pmap`` 里归到它的别名（各带冒号）。"""
    names = [str(book)] + sorted(v for v, b in (pmap or {}).items() if b == str(book) and v != str(book))
    return tuple(f"{x}:" for x in names)


def canon_key(key, pmap: dict[str, str] | None) -> str:
    """格号的册段按 ``pmap`` 换成现册名；不在表里的原样。"""
    v, sep, rest = str(key).partition(":")
    b = (pmap or {}).get(v, v)
    return f"{b}:{rest}" if sep and b != v else str(key)


def ledger_books(fb: Path) -> list[str]:
    """数据目录 ``feedback/uid/`` 下有账的册名。"""
    d = Path(fb) / "uid"
    return sorted(p.stem for p in d.glob("*.jsonl")) if d.is_dir() else []


def book_of_prefix(v: str, books: list[str]) -> str:
    """事件格号的册段 → 有账的册名（同名优先；没有同名账才按别名认；都认不上原样返回）。"""
    if v in books:
        return v
    hit = [b for b in books if v in vol_aliases(b)]
    return hit[0] if len(hit) == 1 else v


def old_name_gate(led: Ledger, res: dict, hum_ev: dict, old_names, same=None) -> int:
    """``migrate-plan --old-name``：老册名下的人裁（切分是老跑次的，没锚框）只认「账上这格某一版的字＝人裁字」的；
    别的（「各版同格」但账上无字、各版字都不同）移进清单、不配 u，留在老册名下（脉经 02→2，12-05 MJ/GM2）。返回移走几条。"""
    same = same or (lambda a, b: a == b)
    olds = tuple(f"{x}:" for x in old_names)
    if not olds:
        return 0
    chars: dict = {}
    for d in led.lines:
        for c, ch in (d.get("chars") or {}).items():
            chars.setdefault(c, set()).add(ch)
    keep, n = [], 0
    for x in res["human"]:
        e = hum_ev.get(x["id"])
        if e is None or not str(e.target.key).startswith(olds):
            keep.append(x)
            continue
        p = e.payload or {}
        mine = [c for c in (p.get("shape"), p.get("reading")) if c]
        have = chars.get(x["cell"]) or set()
        if mine and any(same(m, h) for m in mine for h in have):
            keep.append(x)
            continue
        n += 1
        why = "账上各版都没字" if not have else f"人裁「{'／'.join(mine) or '无字'}」，账上各版是「{'／'.join(sorted(have))}」"
        res["清单"].append({"类别": "人裁", "键": x["cell"], "理由": f"老册名格号（{e.target.key}）对不上字，不配：{why}"})
    res["human"] = keep
    if n:
        c = res["守恒"]["human"]
        c["迁出"] -= n
        c["没迁"] += n
        res["人裁迁出方式"] = dict(Counter(x["how"] for x in keep))
    return n


def _copy(e, *, payload: dict | None = None, anchor_u: int | None = None, key: str | None = None):
    from ._cv import Event
    d = e.model_dump(mode="json")
    d["id"] = e.id + SUFFIX
    d["batch"] = e.batch + SUFFIX
    if payload is not None:
        d["payload"] = payload
    d["payload"] = dict(d.get("payload") or {})
    human_legacy.carry(d["payload"], e.id)                        # 原行是登记过的历史裁定：抄件标明，出处核认得
    if key is not None and key != d["target"].get("key"):   # 册名别名（01→1）：抄件格号、册段改用账名
        d["target"]["key"] = key
        d["target"]["book"] = key.split(":", 1)[0]
    if anchor_u is not None:
        d["target"]["anchor"] = {**(d["target"].get("anchor") or {}), "u": int(anchor_u)}
    return Event.model_validate(d)


def copy_anchor_patches(event_log, copies) -> set[str]:
    """人裁 ``~u`` 抄件也要带上原件的补锚档（``feedback/anchors/<册>.jsonl``，按事件 id 查）：cv 绑定按 ``ev.id`` 查补锚档，
    抄件 id 多了 ``~u`` 就查不到框，老裁决判 unanchored、人裁绑不上（11-25 全唐文 vj1 004 册 2,036 格 human_unbound）。
    ``copies``＝[(原件 id, 抄件 id, 册)]；抄件已有的不重写（只追加）。→ 写过的文件。"""
    root = Path(event_log.events_dir).parent / "anchors"
    by_book: dict[str, dict[str, str]] = {}
    for old, new, book in copies:
        by_book.setdefault(str(book), {})[old] = new
    files: set[str] = set()
    for book, m in sorted(by_book.items()):
        f = root / f"{book}.jsonl"
        if not f.exists():
            continue
        raw = f.read_text(encoding="utf-8")
        lines = [json.loads(x) for x in raw.splitlines() if x.strip()]
        have = {d.get("event") for d in lines}
        last = {d["event"]: d for d in lines if d.get("event") in m and m[d["event"]] not in have}  # cv 读档后者覆盖：取最后一行
        add = [{**d, "event": m[e]} for e, d in last.items()]
        if add:
            with open(f, "a", encoding="utf-8") as fh:
                if raw and not raw.endswith("\n"):
                    fh.write("\n")
                fh.writelines(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n" for d in add)
            files.add(str(f))
    return files


def anchor_patch_ids(fb_root, book: str) -> set[str]:
    """``feedback/anchors/<册>.jsonl`` 里有补锚档的事件 id。"""
    f = Path(fb_root) / "anchors" / f"{book}.jsonl"
    if not f.exists():
        return set()
    return {json.loads(x).get("event") for x in f.read_text(encoding="utf-8").splitlines() if x.strip()}


def append_anchor_lines(f, lines: list[dict]) -> int:
    """补锚档只追加、同一个事件只留一行（GM2 12-24：anchor-fill --write 每条重复追加一份，推库报主键重复）。
    已在档里的事件 id 不再写；这批里同一事件出现多次只留最后一行。→ 实际写入行数。"""
    f = Path(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    raw = f.read_text(encoding="utf-8") if f.exists() else ""
    have = {json.loads(x).get("event") for x in raw.splitlines() if x.strip()}
    last: dict = {}
    for d in lines:
        if d.get("event") not in have:
            last[d.get("event")] = d
    add = list(last.values())
    if add:
        with open(f, "a", encoding="utf-8") as fh:
            if raw and not raw.endswith("\n"):
                fh.write("\n")
            fh.writelines(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n" for d in add)
    return len(add)


def missing_anchor_copies(copies, patched: set[str]) -> list:
    """``~u`` 抄件缺补锚档：抄件自己没框（``target.anchor.bbox``）、补锚档里没有抄件 id、原件却有 → cv 绑不上（应为 0）。"""
    out = []
    for e in copies:
        if not str(e.id).endswith(SUFFIX) or (e.target.anchor or {}).get("bbox") or e.id in patched:
            continue
        if e.id[:-len(SUFFIX)] in patched:
            out.append(e)
    return out


def boxless_copies(copies, patched: set[str]) -> list:
    """``~u`` 人裁抄件既没框（``target.anchor.bbox``）也没补锚档：cv 只能按 ts／格号老规则认格，常认不上（应为 0）。"""
    return [e for e in copies if str(e.id).endswith(SUFFIX) and not (e.target.anchor or {}).get("bbox")
            and e.id not in patched]


def boxless_ai_pins(evs, patched: set[str], counts_as_pin) -> list:
    """AI 钉（level=ai 的 confirm，带 `anchor.u`）既没框也没补锚档：切分类升版整册重切后 cv 按时间戳掉绑（unanchored，
    GM2 WYG 12-16：33 格）。cv 绑定对 AI 钉不按 u 认格（CV0 12-02 口径不动），改在重切后用身份账补一行锚（`uid anchor-fill --ai`）。"""
    out = []
    for e in evs:
        t, p, a = e.target, e.payload or {}, e.target.anchor or {}
        if (e.kind == "confirm" and t.unit == "cell" and not a.get("bbox") and e.id not in patched
                and isinstance(a.get("u"), int) and not isinstance(a.get("u"), bool)
                and str(p.get("level") or "") == "ai" and counts_as_pin(e)):
            out.append(e)
    return out


def boxless_ai_nou(evs, patched: set[str], counts_as_pin) -> list:
    """AI 钉既没框、没补锚档、又没 u（``anchor.u`` 缺）：补框补不了也认不到格（没有 u 就没法按身份账找框），
    以前干跑不提示、静默漏掉（CV4 12-24）。单列出来，一律不补、退回待审；不要先 ``uid stamp`` 按旧格号补 u。"""
    out = []
    for e in evs:
        t, p, a = e.target, e.payload or {}, e.target.anchor or {}
        if (e.kind == "confirm" and t.unit == "cell" and not a.get("bbox") and e.id not in patched
                and not (isinstance(a.get("u"), int) and not isinstance(a.get("u"), bool))
                and str(p.get("level") or "") == "ai" and counts_as_pin(e)):
            out.append(e)
    return out


ANCHOR_EXCLUDE_WS = "corpus-base"                       # 全局一份，放共享工作区（不分书、不分工作区；CV0 12-24 定）
ANCHOR_EXCLUDE_PATH = "config/anchor_fill_exclude.json"


def _central_anchor_exclude() -> str | None:
    """从中心库 ``files`` 表读全局名单（ws=corpus-base）；读不到（没令牌、没网、没有这行）返回 None。"""
    try:
        from .datastore.connect import connect
        from .datastore.d1conn import query_source
        with query_source("manager/anchor-exclude"):
            cur = connect().cursor()
            cur.execute("SELECT raw FROM files WHERE ws = %s AND src_path = %s", [ANCHOR_EXCLUDE_WS, ANCHOR_EXCLUDE_PATH])
            r = cur.fetchall()
        return r[0][0] if r else None
    except Exception:                                    # noqa: BLE001  读不到一律当「没读到」，由调用方拒写
        return None


def anchor_exclude_rules(fb, central=None) -> dict:
    """补框排除名单（CV0 定名单、manager 读，不写死在代码里）。全局一份，对所有书生效：
    先 env ``GUJI_ANCHOR_EXCLUDE_FILE``（过渡：本地合并文件），再中心库 ``files`` 表 ws=``corpus-base``、
    ``config/anchor_fill_exclude.json``；都读不到＝没读到（``missing`` 有值，``--write`` 拒写）。
    形如 ``{"batches": ["批名",…], "events": ["evt_…",…], "books": ["册",…]}``（batches 全名或前缀 ``批名*``；books 整册不补）。
    名单存在但这本书没条目是正常的。"""
    import json as _j
    import os as _os
    from pathlib import Path as _P
    f = _os.environ.get("GUJI_ANCHOR_EXCLUDE_FILE")
    raw, src = None, None
    if f:
        src = f
        try:
            raw = _P(f).read_text(encoding="utf-8")
        except OSError:
            raw = None
    else:
        src = f"中心库 {ANCHOR_EXCLUDE_WS}:{ANCHOR_EXCLUDE_PATH}"
        raw = (central or _central_anchor_exclude)()
    try:
        d = _j.loads(raw) if raw else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        return {"batches": [], "events": [], "books": [], "file": None, "missing": src}
    return {"batches": list(d.get("batches") or []), "events": list(d.get("events") or []),
            "books": [str(x) for x in d.get("books") or []], "file": src}


def why_anchor_excluded(e, book: str, rules: dict, voided) -> str | None:
    """这条 AI 钉为什么不补框：作废事件、名单上的事件／批／整册；不排除返回 None。"""
    from .u_exclude import split_batch
    if e.id in voided:
        return "事件已作废"
    if e.id in set(rules.get("events") or []) or str(e.id).split("~")[0] in set(rules.get("events") or []):
        return "在待退名单（事件）"
    if str(book) in set(rules.get("books") or []):
        return "在待退名单（整册不补）"
    root, _ = split_batch(getattr(e, "batch", None) or (e.payload or {}).get("batch"), e.id)
    for b in rules.get("batches") or []:
        if root == b or (b.endswith("*") and root.startswith(b[:-1])):
            return f"在待退名单（批 {b}）"
    return None


ANCHOR_SPACE = "raw_page_px@top-right"     # 同 cv feedback.anchor.SPACE（Step3 quad_page 的外接框）


def _alt_col_why(book: str, page: int, cell: str, frame, store) -> str | None:
    """补框取的是主切法的格框。这一页这一列若改用备选切法（alt_cols，书文按备选格出），主格框要和备选列里同号格的字框对得上
    （字框 ≥50% 面积落在格框里），对不上就拒写（备选列上主切法的格会指到别的字，12-24 三国志 14 p33／p85）。
    读不到（没有产物目录、没有备选列、读文件出错）→ None（照旧）；备选列里没有这一格也拒写。"""
    try:
        from .alt_cut import cell_shrink_columns, page_alt_cols
        root = Path(store.root) / book
        cols = page_alt_cols(root, page)
        col = int(cell.split(":")[2])
        if not cols or col not in cols:
            return None
        raw = json.loads((root / "cell_shrink" / f"p{page:04d}.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    ci = raw.get("char_index", raw)
    alt = next((ch for c in cell_shrink_columns(ci, root, page) if c.get("col") == col for ch in c.get("chars", []) if ch.get("id") == cell), None)
    b = (alt or {}).get("bbox_page")
    if not b:
        return f"本列（{col}）改用备选切法，备选列里没有 {cell} 的字框，主切法的格框不能当补锚"
    ix = max(0.0, min(frame[2], b[2]) - max(frame[0], b[0]))
    iy = max(0.0, min(frame[3], b[3]) - max(frame[1], b[1]))
    area = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    if ix * iy / area < 0.5:
        return f"本列（{col}）改用备选切法，主切法 {cell} 的格框与备选列同号格的字框对不上（落在格框内 {ix * iy / area:.0%}），不补"
    return None


def u_anchor_fill(book: str, copies, led, store) -> tuple[list[dict], list[dict]]:
    """给无框无档的 ``~u`` 人裁抄件按身份账出补锚档行：u 在本页现行账行里的格 → 现行切分里这一格的框
    （cv ``bindings._cells_versions``＋``_cell_index``，同 cv 绑定口径）。账行 cells_sha 要等于现行产物戳，否则不补。
    → (补锚档行, 补不了的 [{event, key, u, why}])。不写文件。"""
    from ._cv import _cell_index, _cells_versions
    from .uid.source import page_cells_sha
    from .u_exclude import why_excluded
    memo: dict[int, tuple] = {}
    out, bad = [], []
    for e in copies:
        a = e.target.anchor or {}
        ex = why_excluded(e)
        if ex:
            bad.append({"event": e.id, "key": str(e.target.key), "u": a.get("u"), "why": f"u 回填排除名单 {ex}"})
            continue
        u = a.get("u")
        key = str(e.target.key)
        parts = key.split(":")
        if u is None or len(parts) != 4:
            bad.append({"event": e.id, "key": key, "u": u, "why": "没 u 或格号不是 册:页:列:格"})
            continue
        page = int(parts[1])
        if page not in memo:
            sha = page_cells_sha(book, page, store)
            line = led.by_sha(page, sha) if sha else None
            if not sha:       # 没产物戳＝本机没这页的包，不是账缺行：别误导去跑 uid sync（反馈清单 A 段附加，GM4 12-05）
                memo[page] = (None, f"本机没有本页产物包（先 guji products pack fetch {book} --to <根>，或设 GUJI_PRODUCTS_DIR）")
            elif line is None:
                memo[page] = (None, "账里没有本页现行切分（先 guji uid sync）")
            else:
                vs = _cells_versions(book, page, store)
                cur = vs[-1] if vs and vs[-1][0] == "current" else None
                memo[page] = ({int(v): k for k, v in line["map"].items()}, _cell_index(cur[3]) if cur else {}, sha) \
                    if cur else (None, "本页没有现行切分产物")
        m = memo[page]
        if m[0] is None:
            bad.append({"event": e.id, "key": key, "u": u, "why": m[1]})
            continue
        inv, idx, sha = m
        cell = inv.get(int(u))
        if cell is None:
            bad.append({"event": e.id, "key": key, "u": u, "why": "u 不在本页现行账行（作废或拆并了）"})
            continue
        _, _, col, rest = cell.split(":")
        slot = rest.rstrip("abcdefghijklmnopqrstuvwxyz")
        hit = idx.get((int(col), int(slot), rest[len(slot):]))
        if not hit:
            bad.append({"event": e.id, "key": key, "u": u, "why": f"现行切分里没有 {cell} 的框"})
            continue
        _aw = _alt_col_why(book, page, cell, hit[0], store) if store is not None else None
        if _aw:
            bad.append({"event": e.id, "key": key, "u": u, "why": _aw})
            continue
        out.append({"event": e.id, "key": key, "ts": e.ts, "shape": (e.payload or {}).get("shape"),
                    "anchor": {"v": 1, "space": ANCHOR_SPACE, "bbox": [round(float(x), 2) for x in hit[0]],
                               "source": "backfill:u", "cells_sha": sha},
                    "evidence": {"method": "u", "u": int(u), "at": cell.split(":", 2)[2]}})
    return out, bad


def apply(res: dict, *, ruling_events: dict, human_events: dict, ruling_log, event_log) -> dict:
    """把 `plan` 的迁出真写进本地数据目录（只追加）。→ {裁定, 人裁, 待审条目, 裁定没抄, files}。"""
    from .ruling_write import screen
    from .review import pending_items as P
    files: set[str] = set()
    evs = [_copy(ruling_events[x["cell"]], payload={**x["payload"], "u_migrated": x["how"]}) for x in res["rulings"]]
    ok, bad = screen(evs) if evs else ([], [])
    if ok:
        ruling_log.append(ok)
        files |= {str(ruling_log.batch_path(b)) for b in {e.batch for e in ok}}
    hs = [_copy(human_events[x["id"]], anchor_u=x["u"], key=x["cell"]) for x in res["human"]]
    if hs:
        event_log.append(hs)
        files |= {str(event_log.batch_path(b)) for b in {e.batch for e in hs}}
        # 补锚档按原件的册名找（别名册的档在 anchors/<原册名>.jsonl）
        files |= copy_anchor_patches(event_log, [(e.id[:-len(SUFFIX)], e.id, (lambda o: o.target.book or o.target.key.split(":")[0])(
                                            human_events[e.id[:-len(SUFFIX)]])) for e in hs])
    n_items = 0
    by_file: dict[str, list[dict]] = {}
    for x in res["items"]:
        by_file.setdefault(x["_file"], []).append(x)
    for f, xs in by_file.items():
        st = P.ItemStore(f)
        for x in xs:
            r = st.items.get(x["id"])
            if r is not None and r.get("u") is None:
                st.put(r, op="u", by="u-migrate", why="字格永久编号 u 存量迁移", u=int(x["u"]))
        n_items += st.save()
        files.add(f)
    return {"裁定": len(ok), "人裁": len(hs), "待审条目": n_items,
            "裁定没抄": [{"cell": e.payload.get("cell"), "理由": m} for e, m in bad], "files": sorted(files)}


# ── 收口（2026-11-25，主导线程「u 彻底收尾」）：清单上的再救一批，其余作废记档或转待审 ──────────────────────────────

NEAR = 3          # 列内近邻：同页同列、前后各这么多格以内


def _col_of(cell: str) -> str | None:
    p = cell.split(":")
    return ":".join(p[:3]) if len(p) == 4 else None


def _neighbors(cur: dict, cell: str) -> list[str]:
    """现行账行里与 cell 同页同列、读序前后 NEAR 格以内的格号，按离得近排。cell 不在账里时按格位数字找最近的位置。"""
    col = _col_of(cell)
    if col is None:
        return []
    keys = [k for k in cur["map"] if _col_of(k) == col]
    if not keys:
        return []
    if cell in keys:
        i = keys.index(cell)
    else:
        def pos(k):
            try:
                return int(k.split(":")[3].rstrip("ab"))
            except ValueError:
                return 0
        try:
            want = int(cell.split(":")[3].rstrip("ab"))
        except ValueError:
            return []
        i = min(range(len(keys)), key=lambda j: abs(pos(keys[j]) - want))
        keys.insert(i, cell)
    out = []
    for d in range(1, NEAR + 1):
        for j in (i - d, i + d):
            if 0 <= j < len(keys) and keys[j] != cell:
                out.append(keys[j])
    if cell not in cur["map"]:
        keys.remove(cell)
    return out


def rescue_human(led: Ledger, left: list[dict], same=None, variant=None, taken: set | None = None) -> tuple[list[dict], list[dict]]:
    """清单上的人裁再救一批。→ (迁出 [{id, cell, u, how}], 仍没迁)。

    ⑤ 异体同：人裁字与账上这格的字是高置信异体（cv `variant_group`，如 愼／慎、說／説）→ 迁这格；
    ⑥ 列内近邻同字：同页同列前后 NEAR 格内，账上字＝人裁字（归一表或异体）的格**只有一个** → 迁那格（切分挪过一两格、
       九月旧格号＝列内顺序号的都靠这条）；那格的 u 已被别的人裁占了不算。"""
    same = same or (lambda a, b: a == b)
    variant = variant or (lambda a, b: False)
    taken = set(taken or ())

    def eq(a, b):
        return bool(a) and bool(b) and (same(a, b) or variant(a, b))
    out, rest = [], []
    for x in left:
        h = x.get("_h")
        if h is None:
            rest.append(x)
            continue
        cell = h["cell"]
        pg = _page_of(cell)
        cur = led.page(pg) if pg is not None else None
        mine = [c for c in (h.get("shape"), h.get("reading")) if c]
        if cur is None or not mine:
            rest.append(x)
            continue
        chars = cur.get("chars") or {}
        if cell in cur["map"] and any(variant(m, chars.get(cell, "")) for m in mine):
            u = int(cur["map"][cell])
            if u not in taken:
                out.append({"id": h["id"], "cell": cell, "u": u, "how": "异体同"})
                taken.add(u)
                continue
        hits = [k for k in _neighbors(cur, cell) if any(eq(m, chars.get(k, "")) for m in mine)
                and int(cur["map"][k]) not in taken]
        if len(hits) == 1:
            u = int(cur["map"][hits[0]])
            out.append({"id": h["id"], "cell": cell, "u": u, "how": "列内近邻同字", "now": hits[0]})
            taken.add(u)
            continue
        rest.append(x)
    return out, rest


def close_out(led: Ledger, left: list[dict], *, human_u: set | None = None) -> dict:
    """救不回来的清单怎么收：→ {void: [{stream, id, key, reason}], review: [{cell, u, h, detail}], withdraw: [{id, file}]}。

    - 裁定：一律作废（窗口对不上＝上下文变了，需要时文意重跑会重判；格号不在账＝格已没了）；旧提示词版本的另在 `apply` 后记；
    - 人裁「没字可比，且这格重切过」：判的是旧切分（切坏／非字等），切分已改 → 作废；
    - 人裁格号不在现行账、列内也找不到同字 → 作废（九月旧格号或格已删）；
    - 人裁字≠账上字、这格现在没有带 u 的人裁 → 转待审条目（pending_reason=recheck，让人对着现行切分重看）；已有带 u 的新人裁 → 作废；
    - 待审条目格号不在现行账 → 撤下（withdrawn，不删）。"""
    human_u = set(human_u or ())
    void, review, withdraw = [], [], []
    for x in left:
        cat = x["类别"]
        if cat == "裁定":
            void.append({"stream": "rulings", "id": None, "key": x["键"], "reason": x["理由"]})
        elif cat == "待审条目":
            withdraw.append({"id": x["_id"], "file": x.get("_file"), "reason": x["理由"]})
        elif x.get("_why") == "u_exclude":
            continue                           # 排除名单（u_exclude）：留着不动，等 CV0 解除
        elif "_h" not in x:
            continue                           # 老册名闸（--old-name）挡下的：账上字对不上，按设计留在老册名下，不收口（GM4 12-12，原 KeyError）
        else:
            h, why = x["_h"], x.get("_why")
            cell = h["cell"]
            if why == "char_diff":
                cur = led.page(_page_of(cell))
                u = int(cur["map"][cell])
                if u in human_u:
                    void.append({"stream": "events", "id": h["id"], "key": cell, "reason": x["理由"] + "；这格已有带 u 的人裁"})
                else:
                    review.append({"cell": cell, "u": u, "h": h, "now": (cur.get("chars") or {}).get(cell),
                                   "detail": f"u 迁移挂不上：{x['理由']}（切分变过，原人裁可能判的是挪走的那格），请对着现行切分重看"})
            else:
                void.append({"stream": "events", "id": h["id"], "key": cell,
                             "reason": x["理由"] + ("" if why == "no_char_recut" else "，列内近邻也找不到同字")})
    return {"void": void, "review": review, "withdraw": withdraw}


def void_path(event_log) -> "Path":
    from pathlib import Path
    return Path(event_log.events_dir).parent / "lists" / "u_void"


def check_close_inputs(co: dict | None, review_file: str | None) -> None:
    """收口要写之前先核输入：有人裁要转待审就必须有条目文件。放在任何写入（``apply``、``write_close``）之前调，
    免得 ~u 抄件、作废记档写了一半才报错（11-25 全唐文 046／082）。"""
    if co is not None and co.get("review") and not review_file:
        raise SystemExit(f"✗ 有 {len(co['review'])} 条人裁要转待审，但没给条目文件（--items 或 --review-items，"
                         "如 <数据目录>/feedback/lists/pending/<书>/<册>.items.jsonl，没有会新建）；什么都没写")


def write_close(book: str, co: dict, *, rescued: list[dict], unscreened: list[dict], human_events: dict, event_log,
                review_file: str | None) -> dict:
    """收口真写（只追加）：救回的人裁抄 `~u` 件；作废的记进 `feedback/lists/u_void/<册>.jsonl`（原事件不动）；
    转待审的开条目；撤下的条目 op=withdraw。→ {人裁救回, 作废, 转待审, 撤下, files}。"""
    check_close_inputs(co, review_file)
    import json
    from pathlib import Path
    from .review import pending_items as P
    files: set[str] = set()
    vp = void_path(event_log) / f"{book}.jsonl"
    seen = {(d.get("stream"), d.get("id"), d.get("key")) for d in void_rows(event_log, book)}   # 重跑不重复记（撤销了的不算）
    co = {**co, "void": [v for v in co["void"] if (v["stream"], v["id"], v["key"]) not in seen],
          "review": [r for r in co["review"] if ("events", r["h"]["id"], r["cell"]) not in seen]}
    unscreened = [x for x in unscreened if ("rulings", None, x.get("cell")) not in seen]
    hs = [_copy(human_events[x["id"]], anchor_u=x["u"]) for x in rescued]
    if hs:
        event_log.append(hs)
        files |= {str(event_log.batch_path(b)) for b in {e.batch for e in hs}}
        files |= copy_anchor_patches(event_log, [(e.id[:-len(SUFFIX)], e.id, e.target.book or e.target.key.split(":")[0])
                                            for e in hs])
    at = P.now()
    rows = [{"kind": "u_void", "book": book, **v, "at": at, "by": "u-migrate"} for v in co["void"]]
    rows += [{"kind": "u_void", "book": book, "stream": "rulings", "id": None, "key": x.get("cell"),
              "reason": f"旧提示词版本，seed_admit 不认（{x.get('理由')}）", "at": at, "by": "u-migrate"} for x in unscreened]
    n_void = len(rows)
    rows += [{"kind": "u_review", "book": book, "stream": "events", "id": r["h"]["id"], "key": r["cell"], "u": r["u"],
              "reason": r["detail"], "at": at, "by": "u-migrate"} for r in co["review"]]
    if rows:
        vp.parent.mkdir(parents=True, exist_ok=True)
        with open(vp, "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        files.add(str(vp))
    n_rev = n_wd = 0
    if co["review"]:
        if not review_file:
            raise SystemExit("✗ 有人裁要转待审，但没给条目文件（--review-items）")
        rf = Path(review_file)
        st = P.ItemStore(rf, text_id=rf.parent.name, chapter=rf.name.split(".")[0])
        for r in co["review"]:
            h = r["h"]
            doc = {"recheck": True, "recheck_origin": "u_migrate_voided", "detail": r["detail"],
                   "note": r["detail"], "reopen_cause": "u_migrate_voided", "prior": {"human": h.get("shape") or h.get("reading"), "event": h["id"]}}
            add_recheck(st, P.norm_cell(r["cell"]), doc, u=r["u"], now_char=r.get("now"),
                        by="u-migrate", src="script:u-closeout")
            n_rev += 1
        st.save()
        files.add(str(rf))
    by_file: dict[str, list[dict]] = {}
    for w in co["withdraw"]:
        if w.get("file"):
            by_file.setdefault(w["file"], []).append(w)
    for f, ws in by_file.items():
        st = P.ItemStore(Path(f))
        for w in ws:
            r = st.items.get(w["id"])
            if r is not None and r.get("state") not in ("withdrawn", "closed"):
                st.withdraw(w["id"], by="u-migrate", why=f"u 迁移：{w['reason']}")
                n_wd += 1
        st.save()
        files.add(f)
    return {"人裁救回": len(hs), "作废": n_void, "转待审": n_rev, "撤下": n_wd, "files": sorted(files)}


# ── 全库自检（11-25，GM2 核出「有账册每格最新人裁没 u、也没作废／转待审」8,226 格：
#    根因是 migrate-plan 读事件走了 cv 的页表 rev 闸，换图源前的旧事件（cv 本就不采信）没进清单）──

NOT_HUMAN_SOURCES = ("auto", "llm", "vision", "knn_infer")


def is_human_cell(e, human_vs, counts_as_human) -> bool:
    """GM2 口径：confirm、unit=cell、payload.v ∈ HUMAN_VS、算人裁、payload.source 不是 auto／llm／vision／knn_infer。"""
    t = e.target
    p = e.payload or {}
    return (e.kind == "confirm" and t.unit == "cell" and p.get("v") in human_vs and counts_as_human(e)
            and str(p.get("source") or "") not in NOT_HUMAN_SOURCES)


def latest_by_key(evs, pre, canon=None) -> dict:
    """每格最新一条（按 ts、批次、序号；`~u` 抄件 ts 同原件、批次名在后，所以排在原件之后）。
    ``pre`` 可以是前缀组（册名别名）；给了 ``canon`` 就按它换算后的格号归并（``01:3:2:1`` 与 ``1:3:2:1`` 算同一格）。"""
    out: dict = {}
    for e in sorted((e for e in evs if str(e.target.key).startswith(pre)), key=lambda e: (e.ts, e.batch, e.seq)):
        out[canon(e.target.key) if canon else e.target.key] = e
    return out


def void_rows(event_log, book: str) -> list[dict]:
    """u_void 里现在有效的记档（按文件顺序）：``kind=u_unvoid`` 撤销同 id 在它之前的作废／转待审记档（11-26 救回顺移人裁）。"""
    import json
    vp = void_path(event_log) / f"{book}.jsonl"
    rows: list[dict] = []
    if vp.exists():
        for line in vp.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                if d.get("kind") == UNVOID:
                    if d.get("id"):
                        rows = [r for r in rows if r.get("id") != d["id"]]
                else:
                    rows.append(d)
    return rows


def void_seen(event_log, book: str) -> set:
    """u_void 里记过的人裁事件 id（作废和转待审都算有去向；撤销了的不算）。"""
    return {d["id"] for d in void_rows(event_log, book) if d.get("stream") == "events" and d.get("id")}


def void_ids(event_log, book: str) -> tuple[set, dict]:
    """u_void 里记过的：(事件 id 集合, 裁定 {格号: 记档时间})。裁定作废记档不带 id，按格号＋时间认（记档前写的那条）。"""
    ids, rul = set(), {}
    for d in void_rows(event_log, book):
        if d.get("id"):
            ids.add(d["id"])
        elif d.get("stream") == "rulings" and d.get("key"):
            rul[d["key"]] = max(rul.get(d["key"], ""), str(d.get("at") or ""))
    return ids, rul


UNVOID = "u_unvoid"


def bind_rescue(led: Ledger, left: list[dict], bound: dict[str, str], *, same=None, variant=None,
                taken: set | None = None) -> tuple[list[dict], list[dict]]:
    """⓪ cv 绑定认格（11-26）：清单上的人裁先看 cv 绑定（``feedback.bindings.book_bindings`` → ``usable``，
    status valid／rebound 的 bound）。绑到的格在现行账里、账上字＝人裁字（归一表或异体）、u 没被别的人裁占 → 认这格的 u。
    整列平移、格号前后挪了的人裁（cv 按锚框顺移绑对了）靠这条，不再作废。``bound``＝{事件 id: 现格号}。
    → (救回 [{id, cell, u, how, now}], 其余)。"""
    same = same or (lambda a, b: a == b)
    variant = variant or (lambda a, b: False)
    taken = set(taken or ())
    out, rest = [], []
    for x in left:
        h = x.get("_h")
        cell = bound.get(h["id"]) if h else None
        pg = _page_of(cell) if cell else None
        cur = led.page(pg) if pg is not None else None
        if cur is None or cell not in cur["map"]:
            rest.append(x)
            continue
        now = (cur.get("chars") or {}).get(cell, "")
        u = int(cur["map"][cell])
        if u in taken or not any(c and now and (same(c, now) or variant(c, now)) for c in (h.get("shape"), h.get("reading"))):
            rest.append(x)
            continue
        out.append({"id": h["id"], "cell": h["cell"], "u": u, "how": "cv 绑定", "now": cell})
        taken.add(u)
    return out, rest


def unvoid(book: str, rescued: list[dict], *, human_events: dict, event_log, items_files=(), reason: str,
           by: str = "u-migrate") -> dict:
    """救回已作废／转待审的人裁（只追加）：抄 ``~u`` 件（带锚档）、u_void 记 ``u_unvoid`` 撤销、
    撤下这些人裁转出来的 recheck 待审条目（条目 prior.event 全在救回之列、且没并进网页票的才撤）。
    ``rescued``＝[{id, u, now?}]。→ {抄件, 撤销, 撤下条目, files}。"""
    import json
    from pathlib import Path
    from .review import pending_items as P
    files: set[str] = set()
    have = {e.id for e in event_log.iter_all(raw=True) if e.id.endswith(SUFFIX)}
    hs = [_copy(human_events[x["id"]], anchor_u=x["u"]) for x in rescued if x["id"] + SUFFIX not in have]
    if hs:
        event_log.append(hs)
        files |= {str(event_log.batch_path(b)) for b in {e.batch for e in hs}}
        files |= copy_anchor_patches(event_log, [(e.id[:-len(SUFFIX)], e.id, e.target.book or e.target.key.split(":")[0])
                                            for e in hs])
    live = void_seen(event_log, book)
    at = P.now()
    rows = [{"kind": UNVOID, "book": book, "stream": "events", "id": x["id"], "key": x.get("now") or x.get("cell"),
             "u": x["u"], "reason": reason, "at": at, "by": by} for x in rescued if x["id"] in live]
    if rows:
        vp = void_path(event_log) / f"{book}.jsonl"
        with open(vp, "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        files.add(str(vp))
    ids = {x["id"] for x in rescued}
    n_wd = 0
    for f in items_files:
        st = P.ItemStore(Path(f))
        hit = 0
        for r in list(st.items.values()):
            p = (r.get("doc") or {}).get("prior") or {}
            evs = [e for e in str(p.get("event") or "").split("／") if e]
            if (r.get("state") in ("open", "resolved") and evs and set(evs) <= ids and not p.get("vote")
                    and str(r.get("src") or "") in CLOSEOUT_SRC):
                st.withdraw(r["id"], by=by, why=f"u 迁移：原人裁已按 cv 绑定救回（{reason}）")
                hit += 1
        if hit:
            st.save()
            files.add(str(f))
            n_wd += hit
    return {"抄件": len(hs), "撤销": len(rows), "撤下条目": n_wd, "files": sorted(files)}


def item_files(fb, chapter: str) -> list:
    """这一章的待审条目文件（``feedback/lists/pending/<书>/<章>.items.jsonl``，各书目录都找）。"""
    from pathlib import Path
    root = Path(fb) / "lists" / "pending"
    return sorted(root.glob(f"*/{chapter}.items.jsonl")) if root.exists() else []


def live_items_without_u(path) -> list[dict]:
    """条目文件里活着（open／resolved）却没 u 的条目（各取最新一版）。"""
    import json
    last: dict = {}
    for line in open(path, encoding="utf-8"):
        if line.strip():
            d = json.loads(line)
            last[d["id"]] = d
    return [d for d in last.values() if d.get("state") in ("open", "resolved") and d.get("u") is None]


def fill_items_u(path, book: str, *, by: str, write: bool = False) -> dict:
    """活条目没 u 的按身份账补上（只追加一版，op=u-fill）；现行账里没这格的列出。→ {补, 缺格, 缺格列表}。"""
    from pathlib import Path
    from .review import pending_items as P
    from .u_stamp import u_map_lenient
    todo = live_items_without_u(path)
    us, miss = u_map_lenient(book, [d["cell"] for d in todo])
    n = 0
    if write and us:
        st = P.ItemStore(Path(path))
        for d in todo:
            u = us.get(d["cell"])
            r = st.items.get(d["id"])
            if u is not None and r is not None and r.get("u") is None:
                st.put(r, op="u-fill", by=by, why="按字格身份账补 u", u=u)
                n += 1
        st.save()
    else:
        n = sum(1 for d in todo if d["cell"] in us)
    return {"补": n, "缺格": len(miss), "缺格列表": miss}


def unaccounted(latest: dict, seen: set) -> list:
    """每格最新人裁没 u、也没记作废／转待审的 → [Event]。全库收尾后应为空。"""
    return [e for k, e in sorted(latest.items())
            if not isinstance((e.target.anchor or {}).get("u"), int) and e.id not in seen]


# ── 转待审条目整理（11-25 QTW：同格一条、带候选字）──────────────────────────────────────────

CLOSEOUT_SRC = ("script:u-closeout", "script:u-closeout-web")
_NOT_CHAR = {"", "□", "〓", "■", "unrec", "unk", "?", "？"}


def _is_char(c) -> bool:
    return isinstance(c, str) and len(c) == 1 and c not in _NOT_CHAR


def _join(a, b, sep="／"):
    xs = []
    for v in (a, b):
        for x in (v.split(sep) if isinstance(v, str) else ([] if v is None else [v])):
            if x not in xs and x != "":
                xs.append(x)
    return sep.join(str(x) for x in xs) if all(isinstance(x, str) for x in xs) else xs[0] if xs else None


def merge_docs(a: dict, b: dict) -> dict:
    """两条转待审条目的 doc 合成一条：prior 各键合并（人裁字、票字、事件同时留），detail／note 用「；」接，alt 取并集。"""
    out = {**a, **{k: v for k, v in b.items() if k not in ("prior", "detail", "note", "alt")}}
    pa, pb = a.get("prior") or {}, b.get("prior") or {}
    out["prior"] = {k: _join(pa.get(k), pb.get(k)) for k in dict.fromkeys([*pa, *pb])}
    for k in ("detail", "note"):
        v = _join(a.get(k), b.get(k), sep="；")
        if v:
            out[k] = v
    alt = list(a.get("alt") or [])
    for x in b.get("alt") or []:
        if x.get("c") not in {y.get("c") for y in alt}:
            alt.append(x)
    if alt:
        out["alt"] = alt
    return out


def recheck_alt(doc: dict, now_char: str | None = None) -> list[dict]:
    """候选字：现行字、旧人裁字、票字（去重，非字占位不算）；已有的 alt 保留在前。"""
    alt = list(doc.get("alt") or [])
    have = {x.get("c") for x in alt}
    p = doc.get("prior") or {}
    for c, src in [(now_char, "now"), *[(x, "human") for x in str(p.get("human") or "").split("／")],
                   *[(x, "vote") for x in str(p.get("vote") or "").split("／")]]:
        if _is_char(c) and c not in have:
            alt.append({"c": c, "p": c, "src": src})
            have.add(c)
    return alt


def add_recheck(st, cell: str, doc: dict, *, u: int | None, now_char: str | None, by: str, src: str):
    """开一条转待审条目：这格已有活条目（open／resolved）就并进去（prior、候选合并），不另开；带候选字。"""
    live = [r for r in st.find(cell) if r["cell"] == cell and r["state"] in ("open", "resolved")]
    if live:
        r = live[0]
        merged = merge_docs(r.get("doc") or {}, doc)
        merged["alt"] = recheck_alt(merged, now_char)
        return st.put(r, op="add", by=by, why="u 迁移挂不上（并入）", doc=merged, state="open", _cause="u_migrate_voided",
                      **({"u": u} if u is not None and r.get("u") is None else {}))
    doc = {**doc, "alt": recheck_alt(doc, now_char), "recheck_intent": "ask_again"}
    return st.add(cell, doc, by=by, src=src, why="u 迁移挂不上", u=u, _cause="u_migrate_voided")


def tidy_recheck(st, chars: dict[str, str] | None = None, by: str = "u-migrate") -> dict:
    """就地整理已写出的转待审条目：同格多条（人裁一条＋网页票一条等）并成一条（留最早的，其余撤下、写明并入谁），
    并补候选字（现行字＋旧人裁字＋票字）。``chars``：{格号(不带册): 现行字}。→ {并掉, 补候选}。"""
    chars = chars or {}
    by_cell: dict[str, list[dict]] = {}
    for r in st.items.values():
        if r["state"] in ("open", "resolved"):
            by_cell.setdefault(r["cell"], []).append(r)
    merged = filled = 0
    for cell, rs in by_cell.items():
        ours = [r for r in rs if str(r.get("src") or "") in CLOSEOUT_SRC]
        if not ours:
            continue
        rs = sorted(rs, key=lambda r: (str(r.get("src") or "") in CLOSEOUT_SRC, r.get("at") or "", r["id"]))
        keep, rest = rs[0], rs[1:]
        doc = keep.get("doc") or {}
        for r in rest:
            doc = merge_docs(doc, r.get("doc") or {})
            st.put(r, op="withdraw", by=by, why=f"同格并入 {keep['id']}（u 迁移收口）", state="withdrawn")
            merged += 1
        alt = recheck_alt(doc, chars.get(cell))
        u = keep.get("u") if keep.get("u") is not None else next((r.get("u") for r in rest if r.get("u") is not None), None)
        if rest or alt != (keep.get("doc") or {}).get("alt") or (u is not None and keep.get("u") is None):
            if alt != (keep.get("doc") or {}).get("alt"):
                filled += 1
            st.put(keep, op="edit", by=by, why="u 迁移收口：同格合并、补候选字", doc={**doc, "alt": alt},
                   **({"u": u} if u is not None and keep.get("u") is None else {}))
    return {"并掉": merged, "补候选": filled}


# ── 判无字清单（2b 补空位钉候选；GM2 12-06，GM3 转 sheldon：AI 判无字直接写库 level=ai） ────────────────────

def nochar_cells(events, human_vs, canon=None) -> tuple[list[dict], int]:
    """格最新的「判无字」落定事件（confirm v=nochar_ack、算钉）→ 清单行；返回 (行, 因已有人裁字而跳过的格数)。
    来源分开标：``payload.basis == "ai_nochar"`` → ``ai_nochar``（AI 判无字直接写库，level=ai）；level=human → ``human_ack``
    （人点「确认 AI 判无字」）；其余算 ``ai_other``。**level=ai 不压人裁**：同格有更晚（或同时）的 level=human、给了字的人裁就不列。
    AI 判错的无字格会被钉成空位（钉会改切分，051:39:7 列尾空白格曾被配成「𭽖」），所以来源列留给抽查。"""
    from .feedback.levels import event_level
    pins = [e for e in events if (e.payload or {}).get("v") in human_vs and event_level(e) is not None]
    by_cell: dict[str, list] = {}
    for e in sorted(pins, key=lambda e: (e.ts, e.batch, e.seq)):
        k = canon(e.target.key) if canon else str(e.target.key)
        by_cell.setdefault(k, []).append(e)
    rows, skipped = [], 0
    for k, evs in sorted(by_cell.items()):
        last = evs[-1]
        humans = [e for e in evs if event_level(e) == "human"]
        if humans and (humans[-1].payload or {}).get("v") != "nochar_ack" and (humans[-1].payload or {}).get("shape"):
            skipped += 1 if (last.payload or {}).get("v") == "nochar_ack" else 0
            continue
        if (last.payload or {}).get("v") != "nochar_ack":
            continue
        pl = last.payload or {}
        src = "ai_nochar" if pl.get("basis") == "ai_nochar" else ("human_ack" if event_level(last) == "human" else "ai_other")
        rows.append({"cell": k, "source": src, "event": last.id, "ts": str(last.ts), "by": str(pl.get("by") or ""),
                     "note": str(pl.get("note") or "")})
    return rows, skipped
