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
    from .uid.ledger import UidDuplicateVoided
    cur: dict[str, dict[str, int] | None] = {}
    dups: dict[str, set[str]] = {}

    def ref(cid: str, cells_sha=None):
        book = cid.split(":", 1)[0]
        if cells_sha:
            from .retired_env import reject as _rej
            _rej("GUJI_UID_SKIP_SHA_CHECK", "不用设：页状态戳核对恒开")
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
            if book not in dups:
                led = _ledger(book)
                dups[book] = led.dup_cells() if led is not None and led.exists else set()
            if cid in dups[book]:
                raise UidDuplicateVoided(f"{cid}：{book} 账里登记过「重复格，已作废」，现行账里没有这一格")
            pg = cid.split(":")[1] if cid.count(":") >= 3 else ""
            k = sum(1 for key in m if key.startswith(f"{book}:{pg}:")) if pg.isdigit() else -1
            where = ("" if k < 0 else f"；第 {pg} 页账里{'一格都没有（整页没入账）' if k == 0 else f'已有 {k} 格、缺这一格（页内格号对不上账）'}"
                     f"，先看这页的新旧切分是否一致（guji uid sync {book} 的 entered／stack_pages）")
            raise UidMissing(f"{cid}：{book} 有字格身份账，但现行账里没有这一格（切字后没入账？跑 guji uid advance {book}）{where}")
        return m[cid]
    return ref


def is_full_cell(cid: object) -> bool:
    """`册:页:列:格[ab]`（四段、后三段是数）。"""
    if not isinstance(cid, str) or cid.count(":") != 3:
        return False
    _, p, c, s = cid.split(":")
    s = s.split(".")[0] if s.count(".") == 1 and s.rsplit(".", 1)[1] in "123456789" else s     # 叠格 `…:14.1`（char v0.8）按整格的形状认
    s = s[:-1] if s[-1:] in ("a", "b") else s
    return all(x.lstrip("-").isdigit() for x in (p, c, s))


def _sha_str(sha) -> str | None:
    """锚里的 cells_sha：字符串才核（旧人裁锚可能是 {"row_segment":…} 字典，口径不同，不核）。"""
    return sha if isinstance(sha, str) and sha else None


def anchor_sha(anchor) -> str | None:
    """人裁锚里用来核账行的页状态戳：优先 ``page_sha``（cv ``cell_anchor`` 12-22 起写的串，含 @alt 状态），
    其次字符串形 ``cells_sha``；对象形 ``{row_segment:…}`` 不核。"""
    a = anchor or {}
    return _sha_str(a.get("page_sha")) or _sha_str(a.get("cells_sha"))


_NOSHA = [0]          # 本进程里盖 u 时没带页状态戳、只能按现行账行取的事件数（旧事件不追溯、不拦，只提示一次）
_NOSHA_SAID = [False]


def _say_nosha() -> None:
    if _NOSHA[0] and not _NOSHA_SAID[0]:
        _NOSHA_SAID[0] = True
        import sys
        print(f"提示：{_NOSHA[0]} 条事件没带页状态戳（anchor.page_sha／cells_sha），盖 u 时按现行账行取，核不了重放包是否入账；"
              "写入方请带 page_sha（本进程只提示这一次）", file=sys.stderr)


def _raise_missing(errs: list[str]) -> None:
    if errs:
        from .uid.ledger import UidMissing
        raise UidMissing(f"{len(errs)} 格查不到 u 或页状态戳（cells_sha／page_sha）在身份账里对不上，整批不写（不借同号格）：\n  "
                         + "\n  ".join(errs[:30]) + (f"\n  …共 {len(errs)} 格" if len(errs) > 30 else "")
                         + "\n先 guji uid advance <册> 入账再写")


def u_of(cid: str, ref: Callable[..., object] | None = None, cells_sha=None) -> int | None:
    """完整格号 → u；册没账（`cell_ref` 恒等）或不是完整格号 → None。有账缺格照抛。
    ``cells_sha`` 给了：只认账里同页同 sha 的行，对不上抛 ``UidMissing``（不借同号格）。"""
    if not is_full_cell(cid):
        return None
    r = (ref or _cell_ref())(cid, cells_sha) if cells_sha else (ref or _cell_ref())(cid)
    return r if isinstance(r, int) and not isinstance(r, bool) else None


def u_map(book: str, cells: Iterable[str], ref: Callable[[str], object] | None = None, *, scope_pages=None) -> dict[str, int]:
    """`{格号(不带册前缀): u}`；册没账 → 空字典（调用方据此走旧路）。
    账里登记过「重复格，已作废」的格（``UidDuplicateVoided``）跳过，并在 stderr 列明（GM2 12-26）；没有这种登记的缺号照旧抛 ``UidMissing``。
    ``scope_pages``（``--only-pages`` 的页集合）给了：范围外页的缺号只告警、不挡范围内的页；范围内缺号仍整批抛。"""
    from .uid.ledger import UidDuplicateVoided, UidMissing
    ref = ref or _cell_ref()
    out: dict[str, int] = {}
    dup: list[str] = []
    out_miss: list[str] = []
    for c in cells:
        bare = str(c).split(":", 1)[1] if str(c).count(":") == 3 else str(c)
        full = f"{book}:{bare}"
        if not is_full_cell(full):
            continue
        try:
            u = u_of(full, ref)
        except UidDuplicateVoided:
            dup.append(bare)
            continue
        except UidMissing:
            try:
                pg = int(bare.split(":")[0])
            except ValueError:
                raise
            if scope_pages is not None and pg not in scope_pages:
                out_miss.append(bare)
                continue
            raise
        if u is None:
            return {}                     # 册没账：cell_ref 恒等
        out[bare] = u
    if dup or out_miss:
        import sys
        if dup:
            print(f"提示：{book} 有 {len(dup)} 格账里登记过「重复格，已作废」，取号时跳过：{', '.join(dup[:20])}", file=sys.stderr)
        if out_miss:
            print(f"⚠ {book} 范围外 {len(out_miss)} 格现行账里没有（--only-pages，只告警不挡范围内的页）：{', '.join(out_miss[:20])}", file=sys.stderr)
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
    out = {"map": led.u_map(), "u_max": led.u_max(),
           "u_retired": [led.retired()[u] for u in sorted(led.retired())]}
    dup = sorted(led.dup_cells())
    if dup:
        out["dup_cells"] = dup          # 登记过「重复格，已作废」的格：导出跳过（from_pages_json 用同一份判断）
    return out


def moved_checker(book: str):
    """→ ``ok(u, a, prev_a)``：身份账里 u 现在就在格 ``a``、且以前在 ``prev_a``（``页:列:格``，不带册前缀）——账已对齐、书文还是旧格号。
    账没有这段历史（包括被 compact 掉的）一律 False。没账 → None。"""
    led = _ledger(book)
    if led is None or not led.exists:
        return None
    strip = lambda k: str(k or "").split(":", 1)[-1]      # noqa: E731

    def ok(u: int, a: str, prev_a: str) -> bool:
        now = led.cell_of(u)
        return bool(now) and strip(now) == a and any(strip(h["cell"]) == prev_a for h in led.history(u) if h["cell"])
    return ok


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


def _check_preset(cell, u, sha, ref, errs: list[str], what: str) -> None:
    """预置了 u 又带页状态戳：核「这个 u 在该戳那版账行里是不是这一格」，对不上逐格记进 errs。没戳／不是整数 u／册没账不核。"""
    from .uid.ledger import UidMissing
    if not sha or not is_full_cell(cell) or not isinstance(u, int) or isinstance(u, bool):
        return
    from .retired_env import reject as _rej
    _rej("GUJI_UID_SKIP_SHA_CHECK", "不用设：页状态戳核对恒开")
    try:
        r = ref(cell, sha)
    except UidMissing as ex:
        errs.append(f"{cell}（{what}）：{ex}")
        return
    if isinstance(r, int) and r != u:
        errs.append(f"{cell}（{what}）：事件带 u{u}，但账里该戳那版这一格是 u{r}")


def stamp_rulings(evs: list, ref: Callable[[str], object] | None = None, errs: list[str] | None = None) -> int:
    """裁定事件盖 `payload.u`（只盖 `payload.cell` 是完整格号的）。→ 盖了几条。已有 u 的不动。
    带 cells_sha 对不上账的格逐格收集，扫完一次报全（`errs` 给了就只追加不抛，由调用方汇总）。"""
    from .uid.ledger import UidMissing
    ref = ref or _cell_ref()
    own = errs is None
    errs = [] if errs is None else errs
    n = 0
    for e in evs:
        if not hasattr(e, "payload"):
            continue
        p = e.payload if e.payload is not None else {}
        a_sha = anchor_sha(getattr(getattr(e, "target", None), "anchor", None))      # 先认 target.anchor.page_sha（GM3 写的位置）
        p_sha = _sha_str(p.get("page_sha")) or _sha_str(p.get("cells_sha"))          # 兼容 payload.page_sha、旧的 payload.cells_sha
        if a_sha and p_sha and a_sha != p_sha:
            errs.append(f"{p.get('cell')}（裁定 {e.id}）：anchor 的页状态戳与 payload 的不一致（{a_sha[:16]}… ≠ {p_sha[:16]}…）")
            continue
        sha = a_sha or p_sha
        if "u" in p:                             # 预置 u：有戳就核这个 u 在该戳那版里是不是这一格
            _check_preset(p.get("cell"), p.get("u"), sha, ref, errs, f"裁定 {e.id}")
            continue
        try:
            u = u_of(p.get("cell"), ref, sha)
        except UidMissing as ex:
            errs.append(f"{p.get('cell')}（裁定 {e.id}）：{ex}")
            continue
        if not sha:
            _NOSHA[0] += 1
        if u is not None:
            p["u"] = u
            e.payload = p
            n += 1
    if own:
        _raise_missing(errs)
    return n


def stamp_human(evs: list, ref: Callable[[str], object] | None = None, errs: list[str] | None = None) -> int:
    """`unit=cell` 的人裁事件盖 `target.anchor["u"]`。→ 盖了几条。已有的不动。
    页状态戳（`anchor.page_sha`，其次字符串形 `cells_sha`）对不上账的格逐格收集，扫完一次报全。"""
    from .u_exclude import why_excluded
    from .uid.ledger import UidMissing
    ref = ref or _cell_ref()
    own = errs is None
    errs = [] if errs is None else errs
    n = 0
    for e in evs:
        t = getattr(e, "target", None)
        if t is None or t.unit != "cell":
            continue
        if "u" in (t.anchor or {}):
            _check_preset(t.key, t.anchor.get("u"), anchor_sha(t.anchor), ref, errs, f"人裁 {e.id}")
            continue
        if why_excluded(e):                    # u 回填排除名单（u_exclude）：不盖，require_u 会点名拒写
            continue
        sha = anchor_sha(t.anchor)
        try:
            u = u_of(t.key, ref, sha)
        except UidMissing as ex:
            errs.append(f"{t.key}（人裁 {e.id}）：{ex}")
            continue
        if not sha:
            _NOSHA[0] += 1
        if u is not None:
            t.anchor = {**(t.anchor or {}), "u": u}
            n += 1
    if own:
        _raise_missing(errs)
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


def no_u_message(new: list[str], found: dict) -> str:
    f, cell = found[new[0]]
    files = sorted({found[i][0] for i in new})
    return (f"{len(new)} 条新事件的册有字格身份账却没带 u（不经 manager 写的？manager 的 EventLog／RulingLog 会自动盖 u），"
            f"中心库拒收。如 {new[:3]}（{f}，格 {cell}）。补法：`guji uid stamp {' '.join(files[:3])} --write`"
            f"（按身份账给同一份切分上的行就地补 u，补不上的列出来）后再推")


def stamp_strict(evs: list) -> list:
    """盖 u 并核（同 append 前的守卫）：给不经 manager 的 `EventLog`／`RulingLog` 子类、直接交 cv 写的路径用。"""
    return _stamp_all(evs)


def _stamp_all(evs: list) -> list:
    evs = list(evs)
    ref = _cell_ref()
    errs: list[str] = []                       # sha 对不上的格逐格收齐，一次报全再整批拒（不做「只跳过几格」）
    stamp_rulings([e for e in evs if getattr(e, "kind", None) == "ctx_ruling"], ref, errs)
    stamp_human([e for e in evs if getattr(e, "kind", None) not in ("ctx_ruling", *U_EXEMPT_KINDS)], ref, errs)
    _raise_missing(errs)
    require_u(evs)
    stamp_ai_bbox(evs)
    return evs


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
