"""给要写进库的东西盖字格永久编号 u（T2，设计稿已删、见 git 历史；现行见 doc/参考/字格身份账.md）。

u 来自 `cell_ref()`（T1 字格身份账）：册**有账**时返回 int，册**没账**时恒等返回格号字符串——这时一律**不盖**，
写出来的东西与以前逐字节相同。有账但查不到这一格，`cell_ref` 报错，这里不吞：宁可整批不写，也不写半截（先 `guji uid advance <册>`）。

- 裁定（`ctx_ruling`）：`payload.u`（cv `RulingStore` 按 (group, 册, payload.u) 查，T3）；
- 人裁事件（`unit=cell`）：`target.anchor["u"]`（`EventTarget` 是 cv 的 pydantic 模型，多的字段会丢，只能放自由字典 anchor）。

格号照写（人读方便），身份以 u 为准：册有账的写入一律带 u（写不出整批报错，见下「写入一律以 u 为准」），
读的时候册有账而没带 u 的旧记录不再按格号作数（`current_cell` 返回 None）——2026-11-25 全库存量已补 u，
补不上的记了作废（`feedback/lists/u_void/<册>.jsonl`）。册没账的书照旧按格号，行为不变。
"""
from __future__ import annotations

import os
from typing import Callable, Iterable


def _cell_ref() -> Callable[[str], object]:
    """批量用的 cell_ref：同一次调用里每册只读一次账、只建一次「格号→u」表（`cell_ref` 逐格查要每次重算各页最后一行）。
    口径同 `cell_ref`：册没账恒等返回格号；有账缺格抛 `UidMissing`。"""
    from . import cell_ref as _cr
    from .cell_ref import UidMissing, _ledger
    cur: dict[str, dict[str, int] | None] = {}

    def ref(cid: str, cells_sha=None):
        book = cid.split(":", 1)[0]
        if cells_sha and not os.environ.get(_cr.SKIP_SHA_ENV):
            led = _ledger(book)
            if led is not None and led.exists:       # 给了 sha：只认同页同 sha 的账行，不借同号（CV4 12-22）
                return _cr.cell_ref(cid, cells_sha=cells_sha)
        if book not in cur:
            led = _ledger(book)
            cur[book] = led.current() if led is not None and led.exists else None
        m = cur[book]
        if m is None:
            return cid
        if cid not in m:
            raise UidMissing(f"{cid}：{book} 有字格身份账，但现行账里没有这一格（切字后没入账？跑 guji uid advance {book}）")
        return m[cid]
    return ref


def is_full_cell(cid: object) -> bool:
    """`册:页:列:格[ab]`（四段、后三段是数）。"""
    if not isinstance(cid, str) or cid.count(":") != 3:
        return False
    _, p, c, s = cid.split(":")
    s = s[:-1] if s[-1:] in ("a", "b") else s
    return all(x.lstrip("-").isdigit() for x in (p, c, s))


def _sha_str(sha) -> str | None:
    """锚里的 cells_sha：字符串才核（旧人裁锚可能是 {"row_segment":…} 字典，口径不同，不核）。"""
    return sha if isinstance(sha, str) and sha else None


def _anchor_sha(anchor) -> str | None:
    """人裁锚的页状态戳：先 `page_sha`（串，含 `@alt` 备选状态，cv f7b684a9），再 `cells_sha` 是串的；对象形 `{row_segment: …}` 不核。"""
    a = anchor or {}
    return _sha_str(a.get("page_sha")) or _sha_str(a.get("cells_sha"))


class UidMissingMany(Exception):
    """一批里有多格盖不出 u：逐格收集后一起报（不只报第一格）。继承 UidMissing 的调用方照常 except。"""


def _missing_cls():
    from .cell_ref import UidMissing

    class _UM(UidMissing, UidMissingMany):
        pass
    return _UM


def u_of(cid: str, ref: Callable[..., object] | None = None, cells_sha=None) -> int | None:
    """完整格号 → u；册没账（`cell_ref` 恒等）或不是完整格号 → None。有账缺格照抛。
    ``cells_sha`` 给了：只认账里同页同 sha 的行，对不上抛 ``UidMissing``（不借同号格）。"""
    if not is_full_cell(cid):
        return None
    r = (ref or _cell_ref())(cid, cells_sha) if cells_sha else (ref or _cell_ref())(cid)
    return r if isinstance(r, int) and not isinstance(r, bool) else None


def u_map(book: str, cells: Iterable[str], ref: Callable[[str], object] | None = None) -> dict[str, int]:
    """`{格号(不带册前缀): u}`；册没账 → 空字典（调用方据此走旧路）。"""
    ref = ref or _cell_ref()
    out: dict[str, int] = {}
    for c in cells:
        bare = str(c).split(":", 1)[1] if str(c).count(":") == 3 else str(c)
        full = f"{book}:{bare}"
        if not is_full_cell(full):
            continue
        u = u_of(full, ref)
        if u is None:
            return {}                     # 册没账：cell_ref 恒等
        out[bare] = u
    return out


def u_map_lenient(book: str, cells: Iterable[str], ref: Callable[[str], object] | None = None) -> tuple[dict[str, int], list[str]]:
    """同 `u_map`，但现行账里没有的格不抛、列进第二项（开待审条目时用：缺几格不该挡整张单）。册没账 → ({}, [])。"""
    from .uid.ledger import UidMissing
    ref = ref or _cell_ref()
    out: dict[str, int] = {}
    miss: list[str] = []
    for c in cells:
        bare = str(c).split(":", 1)[1] if str(c).count(":") == 3 else str(c)
        full = f"{book}:{bare}"
        if not is_full_cell(full):
            continue
        try:
            u = u_of(full, ref)
        except UidMissing:
            miss.append(bare)
            continue
        if u is None:
            return {}, []
        out[bare] = u
    return out, miss


def _ledger(book: str):
    from .cell_ref import _ledger as L
    return L(book)


def export_uids(book: str) -> dict | None:
    """book-text 导出用（`from_pages_json(uids=…)`）：册有账 → {map, u_max, u_retired}；没账 → None。"""
    led = _ledger(book)
    if led is None or not led.exists:
        return None
    return {"map": led.u_map(), "u_max": led.u_max(),
            "u_retired": [led.retired()[u] for u in sorted(led.retired())]}


def current_cell(p: dict) -> str | None:
    """裁定 payload（或 {cell, u}）→ 它**现在**挂的格号：带 u 且册有账就按账反查（重切、补删字后格号变了也跟着走），
    u 已作废／账里没有 → None；册有账而**没带 u** → None（旧记录：存量迁移补不上 u 的已作废，不再按格号作数）；
    册没账 → 原 `cell`。"""
    cell = p.get("cell")
    u = p.get("u")
    if not is_full_cell(cell):
        return cell
    from .cell_ref import UidMissing, cell_of
    book = cell.split(":", 1)[0]
    led = _ledger(book)
    if led is None or not led.exists:
        return cell
    if not (isinstance(u, int) and not isinstance(u, bool)):
        return None
    try:
        return cell_of(u, book)
    except UidMissing:
        return None


def stamp_rulings(evs: list, ref: Callable[[str], object] | None = None, *, drop_missing: list | None = None,
                  stats: dict | None = None) -> int:
    """裁定事件盖 `payload.u`（只盖 `payload.cell` 是完整格号的）。→ 盖了几条。已有 u 的不动。

    盖不出 u（账里没这一格／同页同 cells_sha 的行里没有）：逐格收集，循环完一起抛 `UidMissing`（含全部格号）；
    给了 `drop_missing`（list）就改为把这些事件放进去、不抛（调用方自己决定丢掉，显式选项）。
    `stats["no_sha"]`＋1＝没带 cells_sha、按现行行盖的条数（只计数提示，不拦）。"""
    from .cell_ref import UidMissing
    ref = ref or _cell_ref()
    n = 0
    bad: list = []
    for e in evs:
        if not hasattr(e, "payload"):
            continue
        p = e.payload if e.payload is not None else {}
        if "u" in p:
            continue
        sha = _sha_str(p.get("cells_sha"))
        if not sha and stats is not None and is_full_cell(p.get("cell")):
            stats["no_sha"] = stats.get("no_sha", 0) + 1
        try:
            u = u_of(p.get("cell"), ref, sha)
        except UidMissing as ex:
            bad.append((e, p.get("cell"), str(ex)))
            continue
        if u is not None:
            p["u"] = u
            e.payload = p
            n += 1
    _report_missing(bad, drop_missing)
    return n


def _report_missing(bad: list, drop_missing: list | None) -> None:
    if not bad:
        return
    if drop_missing is not None:
        drop_missing.extend(e for e, _, _ in bad)
        return
    cells = [c for _, c, _ in bad]
    raise _missing_cls()(f"{len(bad)} 格盖不出 u：{'、'.join(map(str, cells[:30]))}{' …' if len(cells) > 30 else ''}。"
                         f"首条：{bad[0][2]}（要逐格丢掉这几条而不是整批拒：stamp_strict(evs, drop_missing=True)）")


def stamp_human(evs: list, ref: Callable[[str], object] | None = None, *, drop_missing: list | None = None,
                stats: dict | None = None) -> int:
    """`unit=cell` 的人裁事件盖 `target.anchor["u"]`。→ 盖了几条。已有的不动。
    页状态戳先读 `anchor.page_sha`，再读串形 `anchor.cells_sha`；盖不出 u 的逐格收集一起报（同 `stamp_rulings`）。"""
    from .cell_ref import UidMissing
    from .u_exclude import why_excluded
    ref = ref or _cell_ref()
    n = 0
    bad: list = []
    for e in evs:
        t = getattr(e, "target", None)
        if t is None or t.unit != "cell" or "u" in (t.anchor or {}):
            continue
        if why_excluded(e):                    # u 回填排除名单（u_exclude）：不盖，require_u 会点名拒写
            continue
        sha = _anchor_sha(t.anchor)
        if not sha and stats is not None and is_full_cell(t.key):
            stats["no_sha"] = stats.get("no_sha", 0) + 1
        try:
            u = u_of(t.key, ref, sha)
        except UidMissing as ex:
            bad.append((e, t.key, str(ex)))
            continue
        if u is not None:
            t.anchor = {**(t.anchor or {}), "u": u}
            n += 1
    _report_missing(bad, drop_missing)
    return n


def stamp_page_sha(evs: list, store=None) -> int:
    """写事件时带本页产物戳（CV4 12-22）：`ctx_ruling` 补 `payload.cells_sha`，`unit=cell` 的人裁／confirm 补 `target.anchor.page_sha`，
    值＝`page_cells_sha(册, 页, ProductStore)`（含 `@alt` 备选状态）。已有的不动；取不到产物就不补（行为同旧，不拦）。→ 补了几条。"""
    from .uid.source import page_cells_sha
    if store is None:
        try:
            from ._cv import ProductStore
            store = ProductStore()
        except Exception:  # noqa: BLE001 —— 没有产物库就不补
            return 0
    memo: dict = {}
    n = 0

    def sha_of(cid):
        if not is_full_cell(cid):
            return None
        book, page = cid.split(":")[0], int(cid.split(":")[1])
        if (book, page) not in memo:
            try:
                memo[(book, page)] = page_cells_sha(book, page, store)
            except Exception:  # noqa: BLE001
                memo[(book, page)] = None
        return memo[(book, page)]

    for e in evs:
        p = getattr(e, "payload", None)
        t = getattr(e, "target", None)
        if getattr(e, "kind", None) == "ctx_ruling" and p is not None:
            if not _sha_str(p.get("cells_sha")):
                sh = sha_of(p.get("cell"))
                if sh:
                    p["cells_sha"] = sh
                    n += 1
        elif t is not None and t.unit == "cell" and getattr(e, "kind", None) not in U_EXEMPT_KINDS and not _anchor_sha(t.anchor):
            sh = sha_of(t.key)
            if sh:
                t.anchor = {**(t.anchor or {}), "page_sha": sh}
                n += 1
    return n


def stamp_ai_bbox(evs: list, index_of: Callable[[str, int], dict] | None = None) -> int:
    """level=ai 的 confirm（unit=cell）补 `target.anchor.bbox`（现行切分里这一格的框），作按 u 认格之外的第二证据
    （CV0 12-16：切分类升版整册重切后 AI 钉不靠时间戳掉绑）。尽力而为：取不到现行产物就不补，绝不挡写入；已有框的不动。
    `index_of(册, 页)` → cv `_cell_index` 形的 {(列,格,子格): (bbox, kind)}。→ 补了几条。"""
    n = 0
    memo: dict = {}
    for e in evs:
        t = getattr(e, "target", None)
        p = getattr(e, "payload", None) or {}
        if (t is None or getattr(e, "kind", None) != "confirm" or t.unit != "cell" or str(p.get("level") or "") != "ai"
                or (t.anchor or {}).get("bbox") or not is_full_cell(t.key)):
            continue
        try:
            book, page, col, rest = str(t.key).split(":")
            sl = rest.rstrip("ab")
            sub = rest[len(sl):]
            if (book, page) not in memo:
                if index_of is not None:
                    memo[(book, page)] = index_of(book, int(page))
                else:
                    from ._cv import ProductStore, _cell_index, _cells_versions
                    vs = _cells_versions(book, int(page), ProductStore())
                    cur = vs[-1] if vs and vs[-1][0] == "current" else None
                    memo[(book, page)] = _cell_index(cur[3]) if cur else {}
            hit = memo[(book, page)].get((int(col), int(sl), sub))
            if hit:
                t.anchor = {**(t.anchor or {}), "v": 1, "space": "raw_page_px@top-right",
                            "bbox": [round(float(x), 2) for x in hit[0]], "source": "write_ai_bbox"}
                n += 1
        except Exception:
            continue
    return n


# ---- 写入一律以 u 为准（11-25 Sheldon「不要双写太久了，激进一点」）----
# manager 里所有 `from ._cv import EventLog／RulingLog` 都拿到下面两个子类（`_cv._LOCAL` 登记）：
# append 前先盖 u；册有字格身份账而写不出 u 的（格号不全、账上没这一格）整批报错，不再静默只写格号。
# 格号照写（人读方便），身份以 u 为准。

class UidRequired(RuntimeError):
    """册有字格身份账，这条写不出 u。"""


def _has_ledger(book: str, cache: dict) -> bool:
    if book not in cache:
        led = _ledger(book)
        cache[book] = led is not None and led.exists
    return cache[book]


def require_u(evs: list) -> None:
    """盖过 u 之后核：册有账的格级人裁（`unit=cell`）要有 `anchor.u`，按格的裁定（`payload.cell`）要有 `payload.u`。"""
    cache: dict = {}
    bad = []
    for e in evs:
        t = getattr(e, "target", None)
        p = getattr(e, "payload", None) or {}
        if getattr(e, "kind", None) in U_EXEMPT_KINDS:
            continue
        if getattr(e, "kind", None) == "ctx_ruling":
            cell = p.get("cell")
            if isinstance(cell, str) and cell and _has_ledger(cell.split(":", 1)[0], cache) and not isinstance(p.get("u"), int):
                bad.append(f"{e.id}（裁定 {cell}）")
        elif t is not None and t.unit == "cell" and t.key and _has_ledger(str(t.key).split(":", 1)[0], cache) \
                and not isinstance((t.anchor or {}).get("u"), int):
            bad.append(f"{e.id}（人裁 {t.key}）")
    from .u_exclude import why_excluded
    ex = [f"{e.id}（{why_excluded(e)}）" for e in evs if why_excluded(e) and any(b.startswith(f"{e.id}（") for b in bad)]
    if ex:
        raise UidRequired(f"{len(ex)} 条人裁在 u 回填排除名单里（guji_manager/u_exclude.py），不补 u、整批不写："
                          f"{'、'.join(ex[:3])}{' …' if len(ex) > 3 else ''}")
    if bad:
        raise UidRequired(f"{len(bad)} 条写不出字格永久编号 u（册有身份账，格号不全或账上没这一格），整批不写："
                          f"{'、'.join(bad[:5])}{' …' if len(bad) > 5 else ''}。先 guji uid advance <册>")


#: 不是「格级人裁／按格裁定」、不盖 u 也不要求 u 的事件种类：`vis_glyph` 是按图指纹（img_sha）存的看图缓存，`payload.cell` 只给人看。
U_EXEMPT_KINDS = frozenset({"vis_glyph"})


def lacks_u(kind, target: dict | None, payload: dict | None, has_ledger) -> str | None:
    """一行事件（库表列的 dict 形态）是不是「册有账却没带 u」的格级人裁／按格裁定；是 → 格号，否 → None。

    推库闸（``datastore.workcopy.push``／``push_only``）用：不经 manager 写的事件（直接用 cv ``EventLog``、手拼 jsonl）
    绕过了 append 前盖 u，推库时在这里拦下（史記「歲暫歸一」批 11-25）。``has_ledger(册) -> bool``。"""
    t = target or {}
    p = payload or {}
    if kind in U_EXEMPT_KINDS:
        return None
    if kind == "ctx_ruling":
        cell = p.get("cell")
        if isinstance(cell, str) and ":" in cell and has_ledger(cell.split(":", 1)[0]) and not isinstance(p.get("u"), int):
            return cell
        return None
    key = t.get("key")
    if t.get("unit") == "cell" and isinstance(key, str) and ":" in key and has_ledger(key.split(":", 1)[0]) \
            and not isinstance((t.get("anchor") or {}).get("u"), int):
        return key
    return None


def no_u_rows(rows, data) -> dict[str, tuple[str, str]]:
    """扫描出的行里「册有账却没带 u」的事件：``{事件 id: (文件, 格号)}``。账看 ``<数据目录>/feedback/uid/<册>.jsonl`` 在不在。"""
    from pathlib import Path
    from .datastore.scope import EVENT_TABLES
    root = Path(data) / "feedback" / "uid"
    cache: dict[str, bool] = {}

    def has(book: str) -> bool:
        if book not in cache:
            cache[book] = (root / f"{book}.jsonl").exists()
        return cache[book]
    out = {}
    for r in rows:
        if r.tbl not in EVENT_TABLES:
            continue
        cell = lacks_u(r.cols.get("kind"), r.cols.get("target"), r.cols.get("payload"), has)
        if cell:
            out[r.key[1]] = (r.src_path, cell)
    return out


NO_U_ENV = "GUJI_DB_ALLOW_NO_U"


def no_u_message(new: list[str], found: dict) -> str:
    f, cell = found[new[0]]
    files = sorted({found[i][0] for i in new})
    return (f"{len(new)} 条新事件的册有字格身份账却没带 u（不经 manager 写的？manager 的 EventLog／RulingLog 会自动盖 u），"
            f"中心库拒收。如 {new[:3]}（{f}，格 {cell}）。补法：`guji uid stamp {' '.join(files[:3])} --write`"
            f"（按身份账给同一份切分上的行就地补 u，补不上的列出来）后再推；确要照推设 {NO_U_ENV}=1")


def stamp_strict(evs: list, *, with_sha: bool = False, drop_missing: bool = False, store=None) -> list:
    """盖 u 并核（同 append 前的守卫）：给不经 manager 的 `EventLog`／`RulingLog` 子类、直接交 cv 写的路径用。

    ``with_sha``：先给事件补本页产物戳（`stamp_page_sha`），盖 u 时就核「同页同 sha 的行」，不借同号主格的 u
    （near-wenyi／wenyi-batch／ctx_ruling／decision_ai_gap 这类从 pack 里读字写事件的路径用）。
    ``drop_missing``：盖不出 u 的事件逐条从 ``evs`` 里丢掉（就地改，并打印丢了哪几格），不整批拒；缺省整批拒、一次报全所有格。"""
    if with_sha:
        stamp_page_sha(evs, store)
    return _stamp_all(evs, drop_missing=drop_missing, in_place=evs if drop_missing else None)


def _stamp_all(evs: list, *, drop_missing: bool = False, in_place: list | None = None) -> list:
    evs = list(evs)
    ref = _cell_ref()
    dropped: list | None = [] if drop_missing else None
    stats: dict = {}
    stamp_rulings([e for e in evs if getattr(e, "kind", None) == "ctx_ruling"], ref, drop_missing=dropped, stats=stats)
    stamp_human([e for e in evs if getattr(e, "kind", None) not in ("ctx_ruling", *U_EXEMPT_KINDS)], ref,
                drop_missing=dropped, stats=stats)
    if dropped:
        import sys
        ids = {id(e) for e in dropped}
        print(f"丢掉 {len(dropped)} 条盖不出 u 的事件（drop_missing）：" + "、".join(
            str((getattr(e, 'payload', None) or {}).get('cell') or getattr(getattr(e, 'target', None), 'key', '?')) for e in dropped[:20]),
            file=sys.stderr)
        evs = [e for e in evs if id(e) not in ids]
        if in_place is not None:
            in_place[:] = evs
    if stats.get("no_sha"):
        _hint_no_sha(stats["no_sha"])
    require_u(evs)
    stamp_ai_bbox(evs)
    return evs


_HINTED = False


def _hint_no_sha(n: int) -> None:
    """没带页状态戳的写入只计数提示一次（不追溯、不拦）：这些按现行账行盖 u，没入账的备选包会借同号主格的 u。"""
    global _HINTED
    if _HINTED:
        return
    _HINTED = True
    import sys
    print(f"提示：{n} 条事件没带 cells_sha／page_sha，按现行账行盖 u（没入账的备选切法包会借同号主格的 u）；"
          "写事件的路径请带本页产物戳（stamp_strict(evs, with_sha=True)）", file=sys.stderr)


def _guarded(base):
    class Guarded(base):                      # type: ignore[misc, valid-type]
        def append(self, events, *a, **k):
            return super().append(_stamp_all(events), *a, **k)
    Guarded.__name__ = Guarded.__qualname__ = base.__name__
    Guarded.__doc__ = f"{base.__doc__ or ''}\n\n（manager：append 前盖字格永久编号 u，册有账写不出 u 的整批报错。）"
    return Guarded


def _cv_cls(name: str):
    import importlib
    try:
        api = importlib.import_module("open_guji_cv.manager_api")
        if name in getattr(api, "__all__", ()):
            return getattr(api, name)
    except ImportError:
        pass
    mod = {"EventLog": "open_guji_cv.feedback.events", "RulingLog": "open_guji_cv.feedback.rulings"}[name]
    return getattr(importlib.import_module(mod), name)


_CLS: dict = {}


def __getattr__(name: str):
    if name in ("EventLog", "RulingLog"):
        if name not in _CLS:
            _CLS[name] = _guarded(_cv_cls(name))
        return _CLS[name]
    raise AttributeError(name)
