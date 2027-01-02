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




DECISION_BACKOFF_H = 6        # 同 jobs.auto_pages：时间窗往前退一点只会多认页，不会漏；重复靠 ledger 里的 event_ids 去










# ---------------------------------------------------------------- 与 pins-stale 交叉核




# ---------------------------------------------------------------- W0 签名
