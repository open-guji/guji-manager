"""自动重算 W1：认页——中心库游标之后的事件 → (册, 页, 最早重算步)。

设计见 ai-team ``domain/GM/GM2/设计-裁定落库后自动重算-2026-12-02.md`` 第三节、4.1；实施方案 W1。

只认**事件本身指名的页**，不按 ``status``／指纹「过期」捡页（QTW 12-03）：

| 事件 | 读哪里 | 页 | 最早步 |
|---|---|---|---|
| 切分钉 manual-cells（增、改、删） | ``changes`` tbl=verdicts，pk ``[…/manual-cells/items.jsonl, 册:页:列]`` | pk 里的页 | row_segment |
| 钉状态 pin_state（删／过期／复活） | ``events`` stream=pin_state，``payload.u`` | u → 身份账 | 定字步（要 force） |
| 人裁、AI 裁定 | ``events`` stream=events／rulings 等，``target.key``／``payload.cell``／u | 同 ``jobs.auto_pages`` | 定字步 |
| 单字人裁（12-12 起） | Worker ``text_decision``（``/v1/decision/list?since_ingested=``，按入库时间，**不记 changes、没有 rev**） | ``cellKey`` 的页 | 定字步 |
| 文意裁定 ctx_ruling | 同上，``kind``／``target.step`` 认 | 事件所在页（别页等整册轮） | context_decide |
| 册 yaml 带页号的键 | ``books.raw`` 新旧两版 diff（旧版由调用方给） | 键里的页号 | 该键所在步，顶层键 border_detect |
| 字形库刻例增删改、撤库 | ``changes`` tbl=glyph_exemplars（pk 第二列是字）／glyph_evictions（字查表） | 本书**开着的待审条目**里候选（alt、cands、ai）含这个字的格所在页 | glyph_match（要 force） |

字形库那行（Book 12-06 派单第 4 条）：撤／加刻例、改标后，候选里有这个字的待审格要从 3a 起读现行库重判（全唐文 057–059
也/巾 12 格例：从定字步起跑 glyph_match 沿用旧包，撤例不生效）。只捡待审格的页——放行了的格不因换库重跑（出过 v0.1 的册
不整册重跑）；借库（别的工作区的刻例）不认。
册 yaml 其它键、参数、语料、cv 换版**不触发**（那是换配方，照旧人定整册轮），只记进 ``notes``。
人裁／AI 裁定类缺省**不进**出单（``DEFAULT_KINDS``）：v0.1 前的册已由 ``--pages auto`` 按页重放，v0.1 后照「改待审单」
规矩不重跑；要开写 ``kinds=ALL_KINDS``。

读库只走 ``changes (tbl, ws, rev)`` 索引和 ``events``／``books`` 主键，单趟读的行数＝游标区间里这本书的改动数。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .model import Trigger

#: 切分钉所在文件（verdicts 表 pk 第一列的结尾）
PIN_PATH_SUFFIX = "char-segmentation/manual-cells/items.jsonl"

STEP_PIN = "row_segment"
STEP_DECIDE = "char_decide"            # 定字步；老 cv 叫 seed_admit，见 STEP_ALIASES
STEP_CTX = "context_decide"
STEP_LAYOUT = "border_detect"
STEP_GLYPH = "glyph_match"
STEP_ALIASES = {"seed_admit": "char_decide"}

#: 管线步序（keben_body_v2，cv v0.10.x）；装了 cv 时以 load_pipeline 为准，这里只作读不到时的退路
DEFAULT_ORDER = ("page_survey", "invert_detect", "border_detect", "seal_detect", "column_warp", "column_band",
                 "column_end", "column_geometry", "row_segment", "cell_shrink", "glyph_match", "glyph_near",
                 "rare_candidates", "glyph_candidate", "cell_traits", "glyph_vis", "glyph_analyzer", "align_ref",
                 "context_decide", "context_rank", "cell_state", "group_decision", "char_decide",
                 # 按需 3c（cv 12-22）：定字之后只给触发格算 3c，再并进收尾；旧包／全格书没有这两步
                 "glyph_candidate_late", "glyph_final")

KIND_PIN = "manual_cells"
KIND_PIN_STATE = "pin_state"
KIND_RULING = "ruling"
KIND_CTX = "ctx_ruling"
KIND_YAML = "book_yaml_page_key"
KIND_GLYPH = "glyph_lib"
#: 要 force 的事件类：切分钉（重切）、钉状态（不进指纹）、字形库（库指纹算法各 cv 版不一，宁可强跑）；
#: 人裁／AI 裁定（ruling）与文意裁定（ctx_ruling）12-22 起也要：新裁定不进定字收尾各步的指纹，不带 force 会全部「新鲜，跳过」、
#: 包与上一版一字不差而单子 succeeded（CV2：#29125 康熙 03，带 force 的 #29983 才吃进去）
FORCE_KINDS = frozenset({"manual_cells", "pin_state", "glyph_lib", "ruling", "ctx_ruling"})
ALL_KINDS = frozenset({KIND_PIN, KIND_PIN_STATE, KIND_RULING, KIND_CTX, KIND_YAML, KIND_GLYPH})
DEFAULT_KINDS = frozenset({KIND_PIN, KIND_PIN_STATE, KIND_YAML, KIND_GLYPH})
#: 字形库改动看这两张表（glyph_instances／admissions 是每趟放行都会大量增的实例，不认）
GLYPH_TABLES = ("glyph_exemplars", "glyph_evictions")

#: 裁定类事件流（uid 是身份账、不是裁定）
RULING_STREAMS = ("events", "rulings", "vision", "vis_glyph", "wenyi")
#: 册 yaml 顶层带页号的版面覆盖键（params 下按步写的页号字典另认，见 yaml_page_diff）
TOP_PAGE_KEYS = ("vline_overrides", "expected_cols_pages", "crop_fix", "page_overrides")


@dataclass(frozen=True)
class Hit:
    """一条事件认出的一页（内部用；对外换成 ``model.Trigger``，见 ``Hit.trigger``）。"""
    book: str
    page: int
    step: str
    kind: str
    ref: str          # 事件 id／钉子 id／yaml 键路径
    rev: int

    def trigger(self, ws: str) -> Trigger:
        """→ W0 契约的 ``Trigger``（book＝中心库工作区／书 id，vol＝册）。切分钉、钉状态都要 force。"""
        return Trigger(book=ws, vol=self.book, page=self.page, step=self.step, kind=self.kind, rev=self.rev,
                       event_id=self.ref, force=self.kind in FORCE_KINDS)


@dataclass
class Scan:
    """一趟认页的结果。``rev_to`` 是这趟读到的最大 rev（下一趟游标从它起）。"""
    ws: str
    rev_from: int
    rev_to: int
    hits: list[Hit] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)     # 册 → 跳过原因（排除名单）
    leftovers: list[str] = field(default_factory=list)       # 认不出页的事件，进余项
    notes: list[str] = field(default_factory=list)           # 不触发但要知会的（换配方类改动）

    def pages(self) -> dict[str, dict[int, str]]:
        """{册: {页: 最早步}}。"""
        return merge(self.hits)

    def events(self, book: str) -> list[str]:
        return sorted({h.ref for h in self.hits if h.book == book})

    def last_rev(self, book: str) -> int | None:
        rs = [h.rev for h in self.hits if h.book == book]
        return max(rs) if rs else None

    @property
    def triggers(self) -> list[Trigger]:
        """W0 契约形状（``model.Trigger``），按册、页、rev 排。"""
        return [h.trigger(self.ws) for h in self.hits]


# ---------------------------------------------------------------- 步序


def norm_step(s: str) -> str:
    return STEP_ALIASES.get(s, s)


def step_order(pipeline: str | None = None) -> tuple[str, ...]:
    """管线步序。装了 cv 读 ``load_pipeline(pipeline).steps``，读不到退回 ``DEFAULT_ORDER``。"""
    if pipeline:
        try:
            from .._cv import load_pipeline
            st = tuple(norm_step(s) for s in load_pipeline(pipeline).steps)
            if st:
                return st
        except Exception:  # noqa: BLE001 —— 没装 cv／老 cv：用内置步序
            pass
    return DEFAULT_ORDER


def earliest(steps, order=DEFAULT_ORDER) -> str:
    """几步里最早的一步；不在步序里的当最早（保守：多跑不漏跑）。"""
    idx = {s: i for i, s in enumerate(order)}
    steps = [norm_step(s) for s in steps]
    if not steps:
        raise ValueError("earliest：没有步")
    return min(steps, key=lambda s: idx.get(s, -1))


def merge(hits, order=DEFAULT_ORDER) -> dict[str, dict[int, str]]:
    out: dict[str, dict[int, set]] = {}
    for h in hits:
        out.setdefault(h.book, {}).setdefault(int(h.page), set()).add(h.step)
    return {b: {p: earliest(ss, order) for p, ss in sorted(pg.items())} for b, pg in sorted(out.items())}


# ---------------------------------------------------------------- 单条事件 → 页（纯函数）


def _pk(pk) -> list:
    if isinstance(pk, str):
        try:
            pk = json.loads(pk)
        except ValueError:
            return [pk]
    return list(pk or [])


def pin_hit(rev: int, pk) -> Hit | None:
    """``changes`` 里 verdicts 表的一行 → 钉子所在页；不是切分钉 → None。增改删一样认（删钉也要重切）。"""
    pk = _pk(pk)
    if len(pk) < 2 or not str(pk[0]).endswith(PIN_PATH_SUFFIX):
        return None
    pid = str(pk[1])
    parts = pid.split(":")
    if len(parts) < 3:
        return None
    try:
        page = int(parts[1])
    except ValueError:
        return None
    return Hit(parts[0], page, STEP_PIN, KIND_PIN, pid, int(rev))


def _page_of_key(key, book: str | None) -> tuple[str, int] | None:
    """``册:页:列:格`` 或 ``页:列:格`` → (册, 页)。"""
    parts = str(key or "").split(":")
    if len(parts) == 4:
        b, parts = parts[0], parts[1:]
    else:
        b = book
    if not b or len(parts) != 3:
        return None
    try:
        return str(b), int(parts[0])
    except ValueError:
        return None


def _is_ctx(row: dict, target: dict, payload: dict) -> bool:
    k = str(row.get("kind") or "")
    return k in ("ctx_ruling", "context_ruling") or norm_step(str(target.get("step") or "")) == STEP_CTX \
        or str(payload.get("kind") or "") == "ctx_ruling"


def event_hit(row: dict, *, u_page=None) -> Hit | Exception | None:
    """``events`` 表的一行（含 ``raw``）→ 页。

    返回 Hit；与重算无关（身份账流、待审提示类）→ None；该认却认不出页 → ``LookupError``（调用方进余项）。
    ``u_page(book, u) -> int | None``：按身份账把 u 换成现行页（钉状态必用；裁定有 u 时优先用，格号可能已换）。"""
    stream = str(row.get("stream") or "")
    raw = row.get("raw")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    raw = raw or {}
    target = raw.get("target") or {}
    payload = raw.get("payload") or {}
    book = str(row.get("book") or target.get("book") or payload.get("book") or "") or None
    rev = int(row.get("rev") or 0)
    eid = str(row.get("id") or raw.get("id") or "")
    if stream == "pin_state":
        u = payload.get("u")
        page = u_page(book, int(u)) if (u_page and book and isinstance(u, int)) else None
        if page is None:
            return LookupError(f"{eid}：钉状态 {book} u{u} 认不出页（{'身份账里没有' if u_page else '没给身份账'}）")
        return Hit(book, int(page), STEP_DECIDE, KIND_PIN_STATE, eid, rev)
    if stream not in RULING_STREAMS:
        return None
    if str(row.get("kind") or raw.get("kind") or "") in ("needs_review", "cell_review", "admit_candidate"):
        return None                                   # 待审提示，不是裁定
    kind = KIND_CTX if _is_ctx(row, target, payload) else KIND_RULING
    step = STEP_CTX if kind == KIND_CTX else STEP_DECIDE
    u = row.get("u")
    if u is None:
        u = (target.get("anchor") or {}).get("u") if isinstance(target.get("anchor"), dict) else None
        u = u if isinstance(u, int) else payload.get("u") if isinstance(payload.get("u"), int) else None
    if u_page and book and isinstance(u, int):
        page = u_page(book, u)
        if page is not None:
            return Hit(book, int(page), step, kind, eid, rev)
    for k in ((target.get("key") if target.get("unit") == "cell" else None), payload.get("cell")):
        bp = _page_of_key(k, book)
        if bp:
            return Hit(bp[0], bp[1], step, kind, eid, rev)
    if isinstance(target.get("page"), int) and book:
        return Hit(book, int(target["page"]), step, kind, eid, rev)
    return LookupError(f"{eid}：{stream} 事件 {book or '?'} 认不出页（没有 key／cell／u）")


def _int_keyed(d) -> dict[int, object] | None:
    """全是页号键（int 或数字串）的非空字典 → {页: 值}；否则 None。"""
    if not isinstance(d, dict) or not d:
        return None
    out = {}
    for k, v in d.items():
        try:
            out[int(k)] = v
        except (TypeError, ValueError):
            return None
    return out


def yaml_page_diff(old: dict | None, new: dict | None) -> tuple[dict[int, str], list[str]]:
    """册 yaml 新旧两版 → ({页: 最早步}, [其它改了的键路径])。

    带页号的键：顶层 ``TOP_PAGE_KEYS``（步记 border_detect），以及 ``params.<步>`` 下任一值是「页号字典」的键
    （如 ``params.seal_detect.overrides: {92: …}``，步记该步）。页号字典里增、删、改了值的页都算。
    其余任何键变了都只列进第二项（换配方，不触发）。"""
    old, new = old or {}, new or {}
    pages: dict[int, set] = {}
    other: list[str] = []

    def page_dict_diff(a, b, step, path):
        da, db = _int_keyed(a) or {}, _int_keyed(b) or {}
        if a not in (None, {}) and not da or b not in (None, {}) and not db:
            other.append(path)                       # 不是页号字典（形状变了）：当整册键
            return
        for p in set(da) | set(db):
            if da.get(p) != db.get(p):
                pages.setdefault(p, set()).add(step)

    for k in sorted(set(old) | set(new), key=str):
        a, b = old.get(k), new.get(k)
        if k == "params":
            pa, pb = a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}
            for st in sorted(set(pa) | set(pb), key=str):
                sa, sb = pa.get(st), pb.get(st)
                if sa == sb:
                    continue
                if not (isinstance(sa, (dict, type(None))) and isinstance(sb, (dict, type(None)))):
                    other.append(f"params.{st}")
                    continue
                sa, sb = sa or {}, sb or {}
                for kk in sorted(set(sa) | set(sb), key=str):
                    va, vb = sa.get(kk), sb.get(kk)
                    if va == vb:
                        continue
                    if _int_keyed(va) is not None or _int_keyed(vb) is not None:
                        page_dict_diff(va, vb, norm_step(str(st)), f"params.{st}.{kk}")
                    else:
                        other.append(f"params.{st}.{kk}")
            continue
        if a == b:
            continue
        if k in TOP_PAGE_KEYS:
            page_dict_diff(a, b, STEP_LAYOUT, str(k))
        else:
            other.append(str(k))
    return {p: earliest(ss) for p, ss in sorted(pages.items())}, other


# ---------------------------------------------------------------- 读库


def _rows(conn, sql: str, params) -> list[dict]:
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [d[0] for d in cur.description or []]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _ch_rows(conn, ws: str, cols: str, where: str, params, order: bool = True) -> list[dict]:
    """变更账里 ``ws`` 的行（旧单表／分表两种模式；分表模式连冻结的旧账一起读，按 rev 升序）。"""
    names = [c.strip() for c in cols.split(",")]
    if not hasattr(conn, "changes_query"):               # 测试里的简易连接：只有旧单表
        return _rows(conn, f"SELECT {cols} FROM changes WHERE ws = %s AND ({where})" + (" ORDER BY rev" if order else ""), (ws, *params))
    rows = conn.changes_query(ws, cols, where, list(params), "ORDER BY rev" if order else "", legacy=True)
    out = [dict(zip(names, r)) for r in rows]
    if order:
        out.sort(key=lambda r: r["rev"])
    return out


def head_rev(conn, ws: str) -> int:
    """这本书在中心库里最新的 rev（下一趟游标的上限）。"""
    if not hasattr(conn, "changes_query"):
        r0 = _rows(conn, "SELECT max(rev) AS r FROM changes WHERE ws = %s", (ws,))
        return int((r0[0] or {}).get("r") or 0) if r0 else 0
    r = conn.changes_query(ws, "max(rev)", "", [], legacy=True)
    return max([int(x[0]) for x in r if x[0] is not None] or [0])


def scan(conn, ws: str, after: int, upto: int | None = None, *, books=None, exclude=None,
         kinds=DEFAULT_KINDS, u_page=None, prev_yaml=None, order=DEFAULT_ORDER, decision_since: str | None = None,
         decision_seen=frozenset(), decision_client=None) -> Scan:
    """读 ``ws`` 在 (after, upto] 区间里的改动，认出页。

    - ``books``：只看这些册（None＝全书）；``exclude``：{册: 原因} 或 ``f(册) -> 原因 | None``，排除名单里的册
      整册跳过、游标照走（调度器传 ``ledger.excluded`` 包一层）；
    - ``kinds``：认哪几类事件（缺省 ``DEFAULT_KINDS``）；
    - ``u_page(book, u)``：身份账查页（钉状态要它）；
    - ``prev_yaml(book) -> dict | None``：该册上一版 yaml（调度器记在重算账里）；给不出就只记一条 notes、不触发；
    - ``decision_since``：ISO 时间；给了且 ``kinds`` 含人裁（``KIND_RULING``）就另读 text_decision 里此后入库的单字人裁（见 ``decision_hits``），
      ``decision_seen`` 是已进过重算账的 ``dec:<id>``。读不到 Worker 不拦整趟：记进 notes。"""
    upto = head_rev(conn, ws) if upto is None else int(upto)
    sc = Scan(ws=ws, rev_from=int(after), rev_to=upto)
    want = set(books) if books else None
    hits: list[Hit] = []
    seen: dict[str, str | None] = {}

    def excluded_why(b) -> str | None:
        if b not in seen:
            if exclude is None:
                seen[b] = None
            elif callable(exclude):
                try:
                    seen[b] = exclude(b) or None
                except Exception as e:  # noqa: BLE001 —— 读不到排除名单：保守按排除，不出单
                    seen[b] = f"排除名单读不到（{type(e).__name__}）"
            else:
                seen[b] = exclude.get(b)
        return seen[b]

    def keep(b) -> bool:
        if want is not None and b not in want:
            return False
        why = excluded_why(b)
        if why:
            sc.skipped.setdefault(b, str(why))
            return False
        return True

    if KIND_PIN in kinds:
        for r in _ch_rows(conn, ws, "rev, op, pk", "tbl = %s AND rev > %s AND rev <= %s", ("verdicts", after, upto)):
            h = pin_hit(r["rev"], r["pk"])
            if h and keep(h.book):
                hits.append(h)

    ev_kinds = kinds & {KIND_PIN_STATE, KIND_RULING, KIND_CTX}
    if ev_kinds:
        streams = (["pin_state"] if KIND_PIN_STATE in kinds else []) + \
                  (list(RULING_STREAMS) if kinds & {KIND_RULING, KIND_CTX} else [])
        ph = ",".join(["%s"] * len(streams))
        qs = [(f"SELECT id, stream, kind, book, u, rev, raw FROM events WHERE ws = %s AND rev > %s "
               f"AND rev <= %s AND stream IN ({ph}) ORDER BY rev", (ws, after, upto, *streams))]
        if kinds & {KIND_RULING, KIND_CTX}:    # 大模型裁定 12-15 起在 ctx_ruling 表（没有 stream、kind 列，整张表都是 ctx_ruling）
            qs.append(("SELECT id, 'rulings' AS stream, 'ctx_ruling' AS kind, book, u, rev, raw FROM ctx_ruling "
                       "WHERE ws = %s AND rev > %s AND rev <= %s ORDER BY rev", (ws, after, upto)))
        for sql, params in qs:
            for r in _rows(conn, sql, params):
                h = event_hit(r, u_page=u_page)
                if h is None:
                    continue
                if isinstance(h, Exception):
                    b = str(r.get("book") or "")
                    if not b or keep(b):
                        sc.leftovers.append(str(h))
                    continue
                if h.kind in kinds and keep(h.book):
                    hits.append(h)

    if decision_since and KIND_RULING in kinds:
        dh, dleft = decision_hits(ws, decision_since, upto, seen=decision_seen, client=decision_client, keep=keep)
        hits += dh                    # 读不到 Worker 就整趟抛错（游标不动）：吞掉的话游标越过去，这段人裁就永远漏了
        sc.leftovers += dleft
    if KIND_YAML in kinds:
        import yaml
        for r in _ch_rows(conn, ws, "rev, pk", "tbl = %s AND rev > %s AND rev <= %s", ("books", after, upto)):
            pk = _pk(r["pk"])
            b = str(pk[-1]) if pk else ""
            if not b or not keep(b):
                continue
            cur = _rows(conn, "SELECT raw, rev FROM books WHERE ws = %s AND book = %s", (ws, b))
            new = yaml.safe_load(cur[0]["raw"]) if cur else None
            old = prev_yaml(b) if prev_yaml else None
            if old is None:
                sc.notes.append(f"{b}：册 yaml 改了（rev {r['rev']}），没有上一版、不能按页 diff，不触发；有页号键改动请书线核")
                continue
            pages, other = yaml_page_diff(old, new)
            for p, st in pages.items():
                hits.append(Hit(b, p, st, KIND_YAML, f"yaml@{r['rev']}", int(r["rev"])))
            if other:
                sc.notes.append(f"{b}：册 yaml 改了 {'、'.join(other[:8])}{' …' if len(other) > 8 else ''}"
                                f"（rev {r['rev']}，换配方类，不自动重算）")
    if KIND_GLYPH in kinds:
        hits += glyph_hits(conn, ws, after, upto, keep=keep)
    sc.hits = sorted(set(hits), key=lambda h: (h.book, h.page, h.rev, h.ref))
    return sc


DECISION_BACKOFF_H = 6        # 同 jobs.auto_pages：时间窗往前退一点只会多认页，不会漏；重复靠 ledger 里的 event_ids 去


def decision_hits(ws: str, since: str, rev: int, *, seen=frozenset(), client=None, keep=lambda b: True) -> tuple[list[Hit], list[str]]:
    """text_decision 里入库时间晚于 ``since`` 的单字人裁 → (Hit, 认不出页的说明)。

    text_decision 没有 rev（changes 表不记它），所以 Hit 的 ``rev`` 统一记本趟 ``upto``：游标、静默窗口（``rev_times``）都按它走；
    ``ref`` 是决定 id（``dec:<id>``），``seen`` 里已有的（重算账 ``event_ids`` 里出现过）跳过，免得游标不动时每趟重出单。
    没有 cellKey 的行进第二项（余项）。"""
    from datetime import datetime, timedelta, timezone
    if client is None:
        from ..decisions_client import DecisionsClient
        client = DecisionsClient()
    t = datetime.fromisoformat(str(since).replace("Z", "+00:00")) - timedelta(hours=DECISION_BACKOFF_H)
    start = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    hits: list[Hit] = []
    left: list[str] = []
    for r in client.iter_since_ingested(ws, start):
        ref = f"dec:{r.get('id')}"
        if ref in seen:
            continue
        k = r.get("cellKey") or r.get("cell_key")
        bp = _page_of_key(k, str(r.get("book") or "") or None) if k else None
        if bp is None:
            left.append(f"{ref}：text_decision 行 {r.get('book') or '?'} 认不出页（cellKey={k!r}）")
            continue
        if keep(bp[0]):
            hits.append(Hit(bp[0], bp[1], STEP_DECIDE, KIND_RULING, ref, int(rev)))
    return hits, left


def glyph_changes(conn, ws: str, after: int, upto: int) -> dict[str, tuple[int, str]]:
    """区间里本书字形库动过的字 → (最后一次的 rev, 引用)。刻例表 pk＝[ws, 字, 实例]；撤库表 pk＝[实例, 时刻]，字查表。"""
    out: dict[str, tuple[int, str]] = {}
    ph = ",".join(["%s"] * len(GLYPH_TABLES))
    for r in _ch_rows(conn, ws, "rev, tbl, op, pk", f"tbl IN ({ph}) AND rev > %s AND rev <= %s", (*GLYPH_TABLES, after, upto)):
        pk = _pk(r["pk"])
        ch, inst = None, None
        if r["tbl"] == "glyph_exemplars" and len(pk) >= 3:
            ch, inst = str(pk[1]), str(pk[2])
        elif r["tbl"] == "glyph_evictions" and pk:
            inst = str(pk[0])
            got = _rows(conn, "SELECT char FROM glyph_evictions WHERE ws = %s AND instance_id = %s", (ws, inst))
            ch = str(got[0]["char"]) if got and got[0].get("char") else None
        if ch:
            out[ch] = (int(r["rev"]), f"{r['tbl']}:{r['op']}:{ch}:{inst}@{r['rev']}")
    return out


def item_chars(raw) -> set[str]:
    """待审条目 doc 里出现过的候选字：alt[].c／p、cands.list[].c、ai.c。"""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return set()
    doc = (raw or {}).get("doc") or {}
    cs = set()
    for a in doc.get("alt") or []:
        if isinstance(a, dict):
            cs.update(str(a[k]) for k in ("c", "p") if a.get(k))
    for a in ((doc.get("cands") or {}).get("list") or []):
        if isinstance(a, dict) and a.get("c"):
            cs.add(str(a["c"]))
    if isinstance(doc.get("ai"), dict) and doc["ai"].get("c"):
        cs.add(str(doc["ai"]["c"]))
    return cs


def glyph_hits(conn, ws: str, after: int, upto: int, *, keep=lambda b: True) -> list[Hit]:
    """字形库动过的字 → 本书开着的待审条目里候选含这些字的格所在页（从 glyph_match 起）。"""
    chars = glyph_changes(conn, ws, after, upto)
    if not chars:
        return []
    hits = []
    from ..review.pending_items import live_table
    for r in _rows(conn, f"SELECT vol, cell, raw FROM {live_table(conn)} WHERE ws = %s AND state = 'open'", (ws,)):
        b = str(r.get("vol") or "")
        pg = _page_of_key(r.get("cell"), b)
        if not b or pg is None:
            continue
        hit = item_chars(r.get("raw")) & set(chars)
        if not hit or not keep(b):
            continue
        ch = max(hit, key=lambda c: chars[c][0])      # 取最后动的那个字记 rev（合批静默按它算）
        rev, ref = chars[ch]
        hits.append(Hit(b, pg[1], STEP_GLYPH, KIND_GLYPH, f"{ref}→{b}:{r.get('cell')}", rev))
    return hits


# ---------------------------------------------------------------- 与 pins-stale 交叉核


def cross_check(scan_pages: dict[str, set], unapplied: dict[str, set]) -> dict[str, dict[str, list[int]]]:
    """事件认出的钉子页 vs ``guji seg pins-stale`` 的「未生效」页，两路对不上的列出来（进余项）。

    - ``only_events``：有钉子事件、pins-stale 却说已生效（多半那页已被别的单重切过，不必再跑——仍照事件出单，只提示）；
    - ``only_stale``：pins-stale 说未生效、游标区间里却没有事件（钉子早于游标、上一趟漏了，或 main 被换成没吃钉的包）。"""
    out = {}
    for b in sorted(set(scan_pages) | set(unapplied)):
        a, s = set(scan_pages.get(b) or ()), set(unapplied.get(b) or ())
        d = {k: sorted(v) for k, v in (("only_events", a - s), ("only_stale", s - a)) if v}
        if d:
            out[b] = d
    return out


# ---------------------------------------------------------------- W0 签名


def since(book: str, rev_from: int, rev_to: int | None = None, *, conn=None, vols=None, kinds=DEFAULT_KINDS,
          u_page=None, prev_yaml=None, exclude="ledger") -> list[Trigger]:
    """书 ``book``（中心库工作区／书 id）在 (rev_from, rev_to] 之间入库的触发事件 → ``Trigger``。

    只要触发；要余项、跳过原因、换配方提示用 ``scan``。``exclude`` 缺省读重算账排除名单（``ledger.excluded``）。"""
    if conn is None:
        from ..datastore.connect import connect
        conn = connect()
    if exclude == "ledger":
        from . import ledger as L

        def exclude(vol):
            r = L.excluded(book, vol)
            return (r or {}).get("reason") or ("排除名单" if r else None)
    return scan(conn, book, rev_from, rev_to, books=vols, exclude=exclude, kinds=kinds, u_page=u_page,
                prev_yaml=prev_yaml).triggers


def rev_times(conn, ws: str, revs) -> dict[int, str]:
    """rev → 入库时刻（``changes.at``，UTC ISO），给静默窗口用。"""
    revs = sorted({int(r) for r in revs})
    out: dict[int, str] = {}
    for i in range(0, len(revs), 90):
        part = revs[i:i + 90]
        ph = ",".join(["%s"] * len(part))
        if hasattr(conn, "changes_per_ws") and conn.changes_per_ws():
            # 分表不存入库时刻：取覆盖这个 rev 的那次导入的收尾时刻（imports.rev_from < rev <= rev_to）
            for rv in part:
                rows = _rows(conn, "SELECT COALESCE(finished_at, started_at) AS at FROM imports WHERE rev_from < %s AND rev_to >= %s "
                                   "ORDER BY import_id LIMIT 1", (rv, rv))
                if rows and rows[0]["at"]:
                    out[int(rv)] = str(rows[0]["at"])
            part = [rv for rv in part if int(rv) not in out]
            if not part:
                continue
            ph = ",".join(["%s"] * len(part))
        if hasattr(conn, "changes_per_ws") and conn.changes_per_ws():       # 没对上的是切换点之前的：冻结的旧单表
            for r in _rows(conn, f"SELECT rev, at FROM changes WHERE rev IN ({ph})", tuple(part)):
                out[int(r["rev"])] = str(r["at"])
            continue
        for r in _ch_rows(conn, ws, "rev, at", f"rev IN ({ph})", tuple(part), order=False):
            out[int(r["rev"])] = str(r["at"])
    return out
