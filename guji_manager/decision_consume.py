"""text_decision 的 consumed（已落进 book-text）：补标与兜底核对（Sheldon 12-13）。

``consumed`` 的意思：这条**已确定**的人裁（level=human，或被确认的读者票）已经落进 book-text dev。谁落谁标：
land-web 落完字就标（``land_web.consume_plan``）；别的路径（收单、console、cv 重放落的）靠这里的 ``sweep`` 补标——
把待落地（consumed=0）的决定逐格同 book-text 现文本比，一致就标，不一致留着等落。兜底 ``audit`` 反过来核：
标了 consumed 的格 book-text 里是不是真是那个字，不是就报（``--reset`` 撤回标记，让它重新待落地），偶尔跑一次就行。

标法（``consumed_ver``）：
- ``<text_version>``（如 0.1.16；书 ID、册号待审格子上已有，不重复记）：这格 book-text 里就是这个字（落了，或本来就一致）；
- ``superseded``：这格后来有更新的人裁，这条不用落了；
- ``no-text``：不改文本的决定（认不出、破损、确认无字、切坏…），文本等重放，不是落地要管的。
存量行（12-12 前搬来的，consumed 为空）不在待落地里，也不核；要补标存量，``sweep --legacy``（按同一套比法，只标对得上的）。
"""
from __future__ import annotations

import json
from pathlib import Path

LANDABLE = ("confirm", "figure")       # 会改 book-text 一格字的决定；别的 kind 只记事实
NO_TEXT, SUPERSEDED = "no-text", "superseded"
PLACEHOLDERS = ("□", "▣", "〓")      # 认不出／破损的占位符：figure 决定（票值空）在书文里写成哪种都算一致（GM2 12-26：殿本 37／61／98 册会员「认不出」票书文是 ▣／〓，不是漏落）
WINNER_DEAD = "这格现行人裁自己标了 superseded，待核"      # 单列一类，不算漏落（orphan_superseded 先处理赢家的标记）
ABSENT_U = "u 不在 book-text 现文本"   # 单列一类，不算漏落（换包后 u 已不在书文，如殿本 21 册 u39196）


def cell_matches(cell: dict, row: dict, same=None) -> bool:
    """book-text 这一格现在就是这条决定要的样子（口径同 land_web.run 判「要不要改」的反面）。

    要的字按 ``effective_value`` 取（混用字组带文意栏时取文意栏，全 manager 唯一取法）：刻形「巳」文意「已」的格，
    书文落的是「已」，按原字面比会一直「等落」（12-28 殿本抽到 120 行）。"""
    from .review.latest_human import effective_value
    eq = same or (lambda a, b: a == b)
    val = effective_value(row.get("value") or "", row.get("extra"))
    if row.get("kind") == "figure":
        return cell.get("fig") is not None or cell.get("c") in PLACEHOLDERS
    if val == "□":
        return cell.get("c") == "□" and bool(cell.get("lacuna"))
    return bool(cell.get("c")) and eq(cell["c"], val) and not cell.get("lacuna")


def judge(rows: list[dict], winners: dict[tuple, str], lookup, same_for) -> tuple[dict[str, list[str]], dict[str, str]]:
    """待落地的行 → (要标的 {ver: [id]}, 留着等落的 {id: 原因})。

    ``winners``：{(册, u): 这格现行人裁的 id}（同格取最新）；``lookup(册, u)`` → book-text 里这格（没有给 None）；
    ``same_for(册)`` → 同字判定函数。"""
    mark: dict[str, list[str]] = {}
    wait: dict[str, str] = {}
    for r in rows:
        rid, vol, u = r["id"], str(r.get("book") or ""), r.get("u")
        if r.get("kind") not in LANDABLE:
            mark.setdefault(NO_TEXT, []).append(rid)
            continue
        if u is None:
            wait[rid] = "没有 u"
            continue
        win = winners.get((vol, int(u)))
        # 赢家那行自己已经标了 superseded 时，不再拿它去标别的行（12-13 批量标记：赢家被标掉，别的行也跟着被标，这格没有任何存活行）。
        # 这种格这条行只按书文比：一致就标已落；不一致单列「赢家自己已标 superseded」（赢家的标记该先核，见 orphan_superseded），不当成漏落。
        win_dead = bool(win and win != rid and rid not in _ties(winners, (vol, int(u))) and win in _superseded_ids(winners))
        if win and win != rid and rid not in _ties(winners, (vol, int(u))) and not win_dead:
            mark.setdefault(SUPERSEDED, []).append(rid)
            continue
        cell = lookup(vol, int(u))
        if cell is None:
            wait[rid] = ABSENT_U
        elif cell_matches(cell, r, same_for(vol)):
            mark.setdefault("@", []).append(rid)         # ver 由调用方按册补 text_version
        else:
            wait[rid] = WINNER_DEAD if win_dead else "book-text 里还不是这个字"
    return mark, wait


def orphan_superseded(rows: list[dict], winners: dict[tuple, str]) -> list[dict]:
    """标了 ``superseded`` 却找不到「更新的人裁」的行（12-17 脉经 實×2：标 superseded 时的赢家后来没了，字没落、也没人再管）。

    ``superseded`` 是「这格后来有别的人裁，这条不用落」；现在这格现行人裁（``winners``）若不存在、或就是这条自己，
    说明标记过时，该撤回重判（``audit --reset``）；不撤的话 sweep／land-web／audit 都跳过它，字永远对不上。"""
    bad = []
    dead = {r["id"] for r in rows if r.get("consumedVer") == SUPERSEDED}      # 标了 superseded 的；不在这批里读到的（未落地等）算活着
    for r in rows:
        if r.get("kind") not in LANDABLE or r.get("consumedVer") != SUPERSEDED or r.get("u") is None:
            continue
        vol, u = str(r.get("book") or ""), int(r["u"])
        win = winners.get((vol, u))
        if not win:
            kind = "无赢家"
        else:
            group = {win, *_ties(winners, (vol, u))}
            if r["id"] not in group or any(g not in dead for g in group):
                continue       # 真有更新的人裁赢着，或并列副本里还有一条没被标掉（承载这条决定）：标记没错
            kind = "自己是赢家" if win == r["id"] else "并列副本全被标掉"
        bad.append({"id": r["id"], "book": vol, "u": u, "value": r.get("value"), "kind": kind,
                    "why": "标了 superseded 但这格没有更新的人裁"})
    return bad


def audit_rows(rows: list[dict], winners: dict[tuple, str], lookup, same_for) -> list[dict]:
    """标了 consumed 的行里，book-text 里其实不是这个字的（只核现行那条；已被更新人裁盖掉的、不改文本的跳过）。"""
    bad = []
    for r in rows:
        if r.get("kind") not in LANDABLE or r.get("consumedVer") in (NO_TEXT, SUPERSEDED) or r.get("u") is None:
            continue
        vol, u = str(r.get("book") or ""), int(r["u"])
        win = winners.get((vol, u))
        if win and win != r["id"]:
            continue
        cell = lookup(vol, u)
        if cell is None:
            bad.append({"id": r["id"], "book": vol, "u": u, "value": r.get("value"), "why": "u 不在 book-text 现文本"})
        elif not cell_matches(cell, r, same_for(vol)):
            bad.append({"id": r["id"], "book": vol, "u": u, "value": r.get("value"), "now": cell.get("c"), "why": "book-text 里不是这个字"})
    return bad


# ── 接 book-text 与中心库 ───────────────────────────────────────────────────────

class Book:
    """一本书的 book-text 只读视图（部分克隆，只取需要册的 char.json）。"""

    def __init__(self, text_id: str, ws: str, db, root: Path, book_text_url: str | None = None):
        from . import land_web as LW
        self.LW, self.text_id, self.ws, self.db = LW, text_id, ws, db
        self.names = LW.book_names(db, ws)
        self.wt = LW.partial_clone(root / "book-text", book_text_url or "https://github.com/open-guji/book-text")
        self.files = [Path(n).name[:-len(".char.json")] for n in LW._git(self.wt, "ls-tree", "--name-only", "HEAD", LW.bt_dir(text_id) + "/").split()
                      if n.endswith(".char.json")]
        self.stems = {v: LW.vol_stem(self.files, v) for v in self.names}
        LW.sparse_vols(self.wt, text_id, [s for s in self.stems.values() if s])
        self._idx: dict[str, dict] = {}
        self._same: dict[str, object] = {}
        self._same_rep: dict[str, object] = {}
        self.norm_missing: dict[str, str] = {}      # 归一表缺的册（12-28）：落字／标记路径整册停，报表路径记在这里
        self._data = None
        self._root = root
        self.index = json.loads((self.wt / LW.bt_dir(text_id) / "index.json").read_text(encoding="utf-8")) \
            if (self.wt / LW.bt_dir(text_id) / "index.json").exists() else {}

    def text_version(self, vol: str) -> str:
        s = self.stems.get(vol) or ""
        tv = next((c.get("text_version") for c in self.index.get("chapters", []) if str(c.get("file", "")).startswith(s)), None) \
            or self.index.get("text_version") or "0"
        return str(tv)

    def lookup(self, vol: str, u: int):
        if vol not in self._idx:
            s = self.stems.get(vol)
            f = self.wt / self.LW.bt_dir(self.text_id) / f"{s}.char.json" if s else None
            self._idx[vol] = self.LW.u_index(json.loads(f.read_text(encoding="utf-8"))) if f and f.exists() else {}
        return self._idx[vol].get(u)

    def same(self, vol: str):
        if vol not in self._same:
            try:
                if self._data is None:
                    self._data = self.LW.skeleton(self.ws, self._root / "ws" / self.ws, self.db)
                from .charnorm import required_norm
                self._same[vol] = required_norm(self._data, vol).same
            except Exception as e:  # noqa: BLE001 —— 12-28：该有归一表读不到就停这一册（NormMissing），不再退字面比
                from .charnorm import NormMissing
                raise e if isinstance(e, NormMissing) else NormMissing(f"册 {vol} 读码位表失败：{e}") from e
        return self._same[vol]

    def same_report(self, vol: str):
        """只读报表用：归一表缺时仍给逐字面比的函数，但记进 ``norm_missing``（报表要把「缺」写出来，别当没问题）。落字／标记路径不用它，用 ``same``。"""
        from .charnorm import NormMissing
        if vol in self._same_rep:      # 12-28 夜跑：归一表缺的册每格都重建骨架（连库＋db pull 子进程），殿本／全唐文／史記落地比对 2400s 超时；缺也缓存到册
            return self._same_rep[vol]
        try:
            fn = self.same(vol)
        except NormMissing as e:
            self.norm_missing[vol] = str(e)[:200]
            fn = lambda a, b: a == b  # noqa: E731
        self._same_rep[vol] = fn
        return fn


class Winners(dict):
    """{(册, u): 现行人裁 id}；``ties[(册, u)]``＝同 ts 同字的并列副本 id（互不算取代，12-27 GM3）。"""
    ties: dict
    superseded: set      # 现行赢家里自己已标 superseded 的行 id（judge 不拿它去标别的行）


def _superseded_ids(winners) -> set:
    return set(getattr(winners, "superseded", None) or ())


def _ties(winners, key) -> set:
    return set((getattr(winners, "ties", None) or {}).get(key, ()))


def _winners(db, ws: str, rows: list[dict], names) -> dict[tuple, str]:
    from . import land_web as LW
    us = {int(r["u"]) for r in rows if r.get("u") is not None}
    w = Winners()
    w.ties = {}
    w.superseded = set()
    if us:
        for k, v in LW.human_by_book_u(db, ws, us, names).items():
            w[k] = v["id"]
            if v.get("consumed_ver") == SUPERSEDED:
                w.superseded.add(v["id"])
            if v.get("ties"):
                w.ties[k] = list(v["ties"])
    return w


_BOOKS: dict = {}

# 跳读：每册先取 min(book)，再取 book > 上一册的 min，借 (ws, book, u) 索引每册只读约 2 行；
# 原先 SELECT DISTINCT book 要扫整个工作区（十万量级行，每册调 2 次），D1 读数大头（12-14 Sheldon 发现）。
_BOOKS_SQL = ("WITH RECURSIVE b(book) AS (SELECT min(book) FROM text_decision WHERE ws = ? "
              "UNION ALL SELECT (SELECT min(book) FROM text_decision WHERE ws = ? AND book > b.book) FROM b WHERE b.book IS NOT NULL) "
              "SELECT book FROM b WHERE book IS NOT NULL")


def ws_books(db, ws: str) -> list[str]:
    """工作区在 text_decision 里出现过的 book 写法（跳读；同一进程同一库只查一次——册写法几乎不变）。"""
    from . import land_web as LW
    key = (id(db), ws)
    if key not in _BOOKS:
        _BOOKS[key] = [str(r.get("book")) for r in LW.q(db, _BOOKS_SQL, [ws, ws]) if r.get("book") is not None]
    return _BOOKS[key]


def vol_rows(db, dc, ws: str, names, vol: str, **kw) -> list[dict]:
    """某册的决定行。库里 book 字段有补零、别名写法（'03' 对册名 '3'），按册名别名一并取，``book`` 统一成册名
    （否则 sweep 只扫册名原样的行，补零册的约 1.7 千行永远等落；12-14 查出）。"""
    from .u_migrate import book_of_prefix
    from . import land_web as LW
    spellings = {vol}
    books = ws_books(db, ws)
    for b in books:
        if b and b != vol and book_of_prefix(b, list(names)) == vol:
            spellings.add(b)
    out: list[dict] = []
    for b in sorted(spellings):
        for r in dc.iter(ws, book=b, cache=True, ttl=600, **kw):
            if b != vol:
                r = {**r, "book": vol}
            out.append(r)
    # book 字段不是册名（全唐文有 275 行 book＝书 ID，events 原样）：册改认 cell_key 的册段
    namelist = list(names)
    for b in books:
        if not b or b in spellings or book_of_prefix(b, namelist) in namelist:
            continue
        for r in _odd_book_rows(dc, ws, b, kw):
            seg = str(r.get("cellKey") or r.get("cell_key") or "").split(":", 1)[0]
            if seg and book_of_prefix(seg, namelist) == vol:
                out.append({**r, "book": vol})
    return out


def to_land_rows(db, dc, ws: str, names, vol: str) -> list[dict]:
    """待落地（consumed=0）的决定行，补零／别名写法的 book 一并取（同 ``vol_rows``）：原先只查 ``to_land(ws, 册名)``，
    book 写成 '02' 的行（脉經 12-17 查出）永远不在待落地里，sweep 看不见。"""
    from .u_migrate import book_of_prefix
    spellings = {vol} | {b for b in ws_books(db, ws) if b and b != vol and book_of_prefix(b, list(names)) == vol}
    out: list[dict] = []
    for b in sorted(spellings):
        out += [{**r, "book": vol} for r in dc.to_land(ws, b)]
    try:                       # 暂缓批（账校准登记表 human_batch_hold）：不当待落地行，不标已落（事件不动）
        from .account_registry import batch_holds
        held = batch_holds("human_batch_hold", ws)
    except Exception:  # noqa: BLE001
        held = set()
    if held:
        out = [r for r in out if not (r.get("batch") in held and r.get("level") in ("human", None))]
    return out


_ODD: dict = {}


def _odd_book_rows(dc, ws: str, book: str, kw: dict) -> list[dict]:
    key = (id(dc), ws, book, tuple(sorted(kw.items())))
    if key not in _ODD:
        _ODD[key] = list(dc.iter(ws, book=book, cache=True, ttl=600, **kw))
    return _ODD[key]


def sweep(text_id: str, *, apply: bool = False, root: Path | None = None, vols: set[str] | None = None, legacy: bool = False,
          book: Book | None = None, client=None, book_text_url: str | None = None, levels: tuple = ("human", "reader"),
          orphans: str = "") -> dict:
    """待落地（consumed=0）的决定逐格同 book-text 比，一致的标 consumed。``legacy``：存量（consumed 空）也比、也标。
    ``levels`` 加 "ai"＝AI 级放行也查（只用于只读提醒：AI 级 confirm 推库后没落进 book-text 就是「写了没落」，GM2 12-22；落字走 land-web --include-ai）。"""
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = book or Book(text_id, ws, db, root or Path.home() / "land-web", book_text_url)
    out = {"book": text_id, "ws": ws, "marked": {}, "waiting": {}, "vols": {}}
    for vol in sorted(bk.names):
        if vols and vol not in vols:
            continue
        rows = vol_rows(db, dc, ws, bk.names, vol, confirmed=True) if legacy else to_land_rows(db, dc, ws, bk.names, vol)
        rows = [r for r in rows if r.get("level") in levels and r.get("unit", "cell") == "cell"
                and (not legacy or r.get("consumed") is None)]
        if not rows:
            continue
        try:
            bk.same(vol)                                   # 12-28：该有归一表读不到就停这一册，不退字面比（只差码位的格会被当成没落）
        except Exception as e:  # noqa: BLE001
            from .charnorm import NormMissing
            if not isinstance(e, NormMissing):
                raise
            out.setdefault("norm_missing", {})[vol] = str(e)[:200]
            continue
        win = _winners(db, ws, rows, bk.names)
        mark, wait = judge(rows, win, bk.lookup, bk.same)
        tv = bk.text_version(vol)
        n = 0
        for ver, ids in mark.items():
            ver = tv if ver == "@" else ver
            n += len(ids)
            out["marked"][ver] = out["marked"].get(ver, 0) + len(ids)
            if apply:
                dc.mark_consumed(ws, ids, ver)
        out["vols"][vol] = {"rows": len(rows), "mark": n, "wait": len(wait)}
        for why in wait.values():
            if why == ABSENT_U:                              # 单列：u 已不在现文本，不是落字欠账
                out["u_absent"] = out.get("u_absent", 0) + 1
                continue
            if why == WINNER_DEAD:                           # 单列：赢家的 superseded 标记待核，不是落字欠账
                out["winner_superseded"] = out.get("winner_superseded", 0) + 1
                continue
            out["waiting"][why] = out["waiting"].get(why, 0) + 1
    if orphans in ("report", "reset"):      # 12-28：标 superseded 却没有更新人裁的行；reset 只在 --apply 时撤（读不全的册跳过并报 missing）
        o = orphan_scan(text_id, reset=(orphans == "reset" and apply), vols=vols, book=bk, client=dc)
        out["superseded_orphans"] = {k: o[k] for k in ("orphans", "kinds", "vols", "missing", "reset")}
    return out


def audit(text_id: str, *, reset: bool = False, root: Path | None = None, vols: set[str] | None = None, book: Book | None = None,
          client=None, book_text_url: str | None = None) -> dict:
    """兜底核对：标了 consumed 的格，book-text 里是不是真是那个字。``reset`` 把对不上的标记撤回（重新待落地）。"""
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = book or Book(text_id, ws, db, root or Path.home() / "land-web", book_text_url)
    out = {"book": text_id, "ws": ws, "checked": 0, "bad": [], "reset": 0}
    for vol in sorted(bk.names):
        if vols and vol not in vols:
            continue
        rows = [r for r in vol_rows(db, dc, ws, bk.names, vol, consumed=True, confirmed=True) if r.get("level") in ("human", "reader")]
        out["checked"] += len(rows)
        if not rows:
            continue
        try:
            bk.same(vol)
        except Exception as e:  # noqa: BLE001
            from .charnorm import NormMissing
            if not isinstance(e, NormMissing):
                raise
            out.setdefault("norm_missing", {})[vol] = str(e)[:200]
            continue
        win = _winners(db, ws, rows, bk.names)
        bad = audit_rows(rows, win, bk.lookup, bk.same) + orphan_superseded(rows, win)
        out["bad"] += bad
        if reset and bad:
            out["reset"] += dc.reset_consumed(ws, [b["id"] for b in bad])
    return out


def orphan_scan(text_id: str, *, reset: bool = False, root: Path | None = None, vols: set[str] | None = None, book: Book | None = None,
                client=None, book_text_url: str | None = None) -> dict:
    """标了 superseded 却没有更新人裁的行（orphan_superseded）：按册数，``reset`` 才撤标（让它重新待落地，仍走落字守卫／停落）。

    只在**读库完整**的册上撤：这册读决定行或算赢家出错（缺一段）就整册跳过，记进 ``missing``（不算 0）。
    不报「赢家换了谁」：标记时没记赢家 id（GM2/总管 12-28 定，B 方案不做）。"""
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = book or Book(text_id, ws, db, root or Path.home() / "land-web", book_text_url)
    out = {"book": text_id, "ws": ws, "vols": {}, "orphans": 0, "kinds": {}, "missing": {}, "reset": 0, "ids": []}
    for vol in sorted(bk.names):
        if vols and vol not in vols:
            continue
        try:
            rows = [r for r in vol_rows(db, dc, ws, bk.names, vol, consumed=True, confirmed=True) if r.get("level") in ("human", "reader")]
            sup = [r for r in rows if r.get("consumedVer") == SUPERSEDED]
            if not sup:
                continue
            win = _winners(db, ws, rows, bk.names)
        except Exception as e:  # noqa: BLE001 —— 读不全就跳过这册，不撤
            out["missing"][vol] = str(e)[:160]
            continue
        bad = orphan_superseded(rows, win)
        out["vols"][vol] = {"superseded": len(sup), "orphan": len(bad)}
        for b in bad:
            out["kinds"][b["kind"]] = out["kinds"].get(b["kind"], 0) + 1
        out["orphans"] += len(bad)
        out["ids"] += [b["id"] for b in bad]
        if reset and bad:
            out["reset"] += dc.reset_consumed(ws, [b["id"] for b in bad])
    return out


def _cell_tail(k: str) -> str:
    """格号取「页:列:格」（去掉册前缀，vol02:29:2:13a／02:29:2:13a／29:2:13a 都归一）。"""
    return ":".join(str(k or "").split(":")[-3:])


def drop_already_written(book: str, rows: list[dict], existing: list[dict]) -> tuple[list[dict], list[str]]:
    """跨批去重（GM4 12-17）：不改文本的票（切坏 seg_defect、破损等，``v`` 不是 confirm）条目一直开着，collect 每趟用新批名重写，
    而 cv write_events 只在同一批内认 request_id，脉經第2册 20 格因此 12-14 起每约 7 小时重写一批（221 行）。
    ``existing``＝中心库该册现有决定行：同格、同类（kind=v）、同字（value=shape）、同来源（web_vote）已有就不再写。
    confirm 不在此列（定字人裁的幂等归 draft 的「与已有人裁一致」）。返回 (留下的行, 丢掉的格号)。"""
    have = {(_cell_tail(d.get("cellKey")), d.get("kind"), d.get("value") or "")
            for d in existing if d.get("source") == "web_vote"}
    kept, dropped = [], []
    for r in rows:
        v = r.get("v") or (r.get("payload") or {}).get("v")
        shape = r.get("shape") or (r.get("payload") or {}).get("shape") or ""
        if v and v != "confirm" and (_cell_tail(r.get("id")), v, shape) in have:
            dropped.append(str(r.get("id")))
        else:
            kept.append(r)
    return kept, dropped


def drop_unchanged_confirms(rows: list[dict], existing: list[dict]) -> tuple[list[dict], list[str]]:
    """confirm 兜底去重（GM4 12-22）：脉經第 1 册 u969 等 8 格因 request_id 按草稿内容哈希、批名带分钟，每趟当新票重写，
    12-07 前累计 541 行。同格中心库**最新**的人裁（source=web_vote、level=human）字与本票字相同就不再写；
    最新的字不同（后来改判过）仍写，这样 A→B→A 的来回不会被吞。返回 (留下的行, 丢掉的格号)。"""
    last: dict[str, tuple[str, str]] = {}
    for d in existing:
        if d.get("kind") != "confirm" or d.get("level") != "human":
            continue
        t = str(d.get("ts") or d.get("ingestedAt") or d.get("id") or "")
        k = _cell_tail(d.get("cellKey") or d.get("cell_key"))
        if k not in last or t >= last[k][0]:
            last[k] = (t, d.get("value") or "")
    kept, dropped = [], []
    for r in rows:
        pl = r.get("payload") or {}
        v = r.get("v") or pl.get("v")
        shape = r.get("shape") or pl.get("shape") or ""
        lvl = r.get("level") or pl.get("level")
        k = _cell_tail(r.get("id"))
        if v == "confirm" and lvl == "human" and k in last and shape and last[k][1] == shape:
            dropped.append(str(r.get("id")))
        else:
            kept.append(r)
    return kept, dropped
