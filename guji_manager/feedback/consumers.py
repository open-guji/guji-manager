"""消费者：把事件落到该去的地方。

P1 只实现 `gold_add`（事件 → 金标条目），另外两个（glyphdb_admit / glyphdb_recrop）
先给出接口与显式的「未实现」，避免路由表里悄悄丢事件。

**幂等**：每个消费者只处理 `EventLog.pending(consumer)` 里的事件，处理完记账。
"""

from __future__ import annotations
from .. import waive as _waive

from .levels import HUMAN_PROV_SQL, REVOKED_PROV_PREFIX, is_human_prov
from ..products_io import DECIDE_NEW, DECIDE_OLD, DECIDE_STEPS, is_decide_step
from .decide_events import invalidate_decide

import json
import re
import os
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from .._cv import Anchor, GoldItem


def db_id_for(db, key: str) -> str:
    """事件 key → 库实例号（认册旧名下已有的那份），见 `glyph_audit.db_id_for`。"""
    from .glyph_audit import db_id_for as _f
    return _f(db, key)
from .._cv import GoldStore
from .._cv import is_symbol
from .._cv import Event, EventLog, replay_key
from .levels import counts_as_pin, event_level

#: 「这格不是字／原图破损／图形」类负向判定的 `payload.v`（`kind=not_a_char` 事件本身也算）。
_NEGATIVE_VS = ("not_a_char", "damaged", "figure", "unrec")


def is_ai_negative(e) -> bool:
    """AI／机器写的「不是字／破损／图形」判定：不是人裁，不得进排除名单、不得撤字形库人裁刻例、不得落 instances 金标。

    CV4 12-21 定：AI 判「不对」（kind=confirm、v=not_a_char、level=ai、source=char_review）只供 cv seed_admit 后处理读，
    manager 的这几个消费者一律只认 human。判据：`event_level` 为 ai，或 `payload.level` 为 machine／ai。
    没写 level 的老事件按旧口径照常（库内已全回填，缺 level 的只剩人授意批）。"""
    p = getattr(e, "payload", None) or {}
    if not (e.kind == "not_a_char" or (e.kind == "confirm" and p.get("v") in _NEGATIVE_VS)):
        return False
    return event_level(e) == "ai" or p.get("level") in ("ai", "machine")
from .routes import Destination, RouteTable
from .._cv import imread as cv_imread

#: 一次 `glyphdb_admit` 调用里按册记住 (ctx, seed_admit 参数)，见 `_occluded_lookup`。
_OCC_BOOKS: ContextVar[dict | None] = ContextVar("_OCC_BOOKS", default=None)


@dataclass
class ConsumeResult:
    consumer: str
    n_events: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    box_gate_unchecked: int = 0  # 书文读不到这一册、没核的条数（evidence.box_gate=未核）
    box_gate_rebound: int = 0    # 人裁框对不上、按事件 u 改绑到对得上的格再收的条数
    box_gate_pending: int = 0    # 改绑也对不上、不进字形库的条数（待改绑，事件原样留着）
    box_gate_pending_keys: list = None  # type: ignore[assignment]
    bbox_missing: int = 0       # 入库时拿不到页图框、instances.bbox 写了空的条数（读不到这一册产物；新入库一律带框，空的要看得见）
    box_gate_bad: int = 0       # 写入闸（GUJI-884）：字块图的框与书文现行格框对不上的条数（auto／ai 级不收；人裁先按框改绑，找不到进待改绑）
    ai_vision_pool: int = 0     # level=ai 只有看图、没有别的依据，不入刻例的条数（用户 12-24 13:44 答「AI 只看图不算放行依据」）
    variant_pool: int = 0       # 同义异体只有 AI 看图、没人裁，进待核池没入刻例的条数
    no_lib: int = 0            # 正常裁决但按 no_glyph_lib 标志不建库的条数（非错误）
    occluded: int = 0          # 其中：印章遮挡格（不论事件 no_glyph_lib 是什么，一律不建库）
    unbound: int = 0           # glyphdb_admit：绑定判不该采信（重切后待审／作废），不取图、不进库（非错误）
    no_products: int = 0       # glyphdb_admit：本机没有这页现行切分产物、绑定算不出，不取图（换到有产物的机器再消费）
    superseded: int = 0        # glyphdb_admit：库里这一格已是更晚的人裁，旧票不再覆盖（非错误）
    withdrawn: int = 0         # glyphdb_admit：更晚的人裁判切坏／非字／破损，撤掉库里旧的人裁刻例
    borrowed_clash: int = 0    # glyphdb_admit／回库重放：格号与借来的别书刻例同号（如两书都有 01 册），不取图、不进库（GM2 11-28）
    ai_auto: int = 0           # glyphdb_admit：level=ai 的裁决按 provenance=auto 进库（GM2 12-22，脉经「十」记成「干」那类）
    ai_skip_human: int = 0     # 其中被拦下的：库里这格已有人裁刻例，AI 级不覆盖（也计入 skipped）
    no_level: int = 0          # 事件 payload 没写 level、靠批次表认成 human 的（照人裁进库，单列计数不静默）
    held_stop: int = 0         # crop_exclude／glyphdb_admit：命中停落名单或 human_batch_hold 而跳过的条数（不标已处理，撤行后下一趟再处理；GM4 12-28）
    table_hold: int = 0        # glyphdb_admit：表格格（col≥100000）人裁挂起，不进字形库（书文照常落；事件原样在库，要补入库时重放）
    table_hold_keys: list[str] = None   # type: ignore[assignment]
    alt_cut: int = 0           # glyphdb_admit：临时闸（GM2 12-22）——备选切法的列，裁决不进字形库（照常落书文），计数
    alt_cut_keys: list[str] = None   # type: ignore[assignment]  —— 上面那些格的键（清单）
    unbound_keys: list[str] = None   # type: ignore[assignment]  —— 有 u 却在现行切分的绑定里找不到的格（不取图、不进库，GM2 12-23）
    frame_heavy: int = 0       # glyphdb_admit：字块带框重（同字对照，`seg_defect.lib_frame_heavy`），不进库（也计入 no_lib）
    held_unknown: int = 0      # 其中：认不出 ws／名单读不出、判不了停落而跳过的（不放行，告警；GM4 12-28）
    errors: list[str] = None   # type: ignore[assignment]
    revoked_hold: list[str] = None   # type: ignore[assignment]  —— 已撤样本的格上、撤销时刻取不到又和撤销同日的新人裁：不自动入库也不丢，列清单（GM4 12-23）
    frame_heavy_keys: list[str] = None   # type: ignore[assignment]  —— 上面那些格的键与特征，反馈切分查为什么框线没切掉
    retry_ids: list[str] = None   # type: ignore[assignment]  —— 本次没真正处理、不该记「已消费」的事件 id（glyphdb_admit 本机没产物 no_products；12-08 events route 空消费修复）
    reasons: dict = None   # type: ignore[assignment]  —— glyphdb_admit：按设计没入库的事件 id → 原因（no_glyph_lib／叠格／印章遮挡／表格暂缓／备选切法闸…），日报据此扣除
    skip_ids: list = None   # type: ignore[assignment]  —— glyphdb_admit：「没绑上」没入库的 (事件 id, 原因)，admit_pending 不记已消费、另记跳过账（GM2 12-23）
    details: list[dict] = None   # type: ignore[assignment]  —— product_invalidate 逐条：册、步、页、事件、u、本机有无产物（GM2 12-05，MJ 问）

    def __post_init__(self) -> None:
        if self.errors is None:
            self.errors = []
        if self.box_gate_pending_keys is None:
            self.box_gate_pending_keys = []
        if self.table_hold_keys is None:
            self.table_hold_keys = []
        if self.alt_cut_keys is None:
            self.alt_cut_keys = []
        if self.unbound_keys is None:
            self.unbound_keys = []
        if self.frame_heavy_keys is None:
            self.frame_heavy_keys = []
        if self.revoked_hold is None:
            self.revoked_hold = []
        if self.details is None:
            self.details = []
        if self.retry_ids is None:
            self.retry_ids = []
        if self.skip_ids is None:
            self.skip_ids = []
        if self.reasons is None:
            self.reasons = {}

    def _box_gate_dict(self) -> dict:
        """写入闸（GUJI-884）的摘要：关了闸印一句；未核按条数报（读不到册时闸静默失效要看得见）。"""
        from ..cell_box_gate import gate_on
        if not gate_on():
            return {"box_gate": "已关（GUJI_BOX_GATE=0），本次没有核框"}
        d = {k: v for k, v in (("box_gate_unchecked", self.box_gate_unchecked), ("box_gate_bad", self.box_gate_bad),
                               ("box_gate_rebound", self.box_gate_rebound), ("box_gate_pending", self.box_gate_pending)) if v}
        if self.bbox_missing:
            d["bbox_missing"] = self.bbox_missing
        if self.box_gate_pending_keys:
            d["box_gate_pending_keys"] = self.box_gate_pending_keys
        return d

    def to_dict(self) -> dict:
        return {"consumer": self.consumer, "events": self.n_events, "added": self.added,
                "updated": self.updated, "skipped": self.skipped, "no_lib": self.no_lib,
                "ai_auto": self.ai_auto, "ai_skip_human": self.ai_skip_human, "no_level": self.no_level,
                "occluded": self.occluded, "unbound": self.unbound, "no_products": self.no_products,
                "superseded": self.superseded, "withdrawn": self.withdrawn, "borrowed_clash": self.borrowed_clash,
                "table_hold": self.table_hold, "table_hold_keys": self.table_hold_keys, "alt_cut": self.alt_cut, "alt_cut_keys": self.alt_cut_keys,
                **({"unbound_keys": self.unbound_keys} if self.unbound_keys else {}),
                **self._box_gate_dict(),
                "frame_heavy": self.frame_heavy, "frame_heavy_keys": self.frame_heavy_keys, "revoked_hold": self.revoked_hold,
                "errors": self.errors,
                **({"held_stop": self.held_stop} if self.held_stop else {}),
                **({"held_unknown": self.held_unknown} if self.held_unknown else {}),
                **({"retry_ids": self.retry_ids} if self.retry_ids else {}),
                **({"skip_ids": [list(x) for x in self.skip_ids]} if self.skip_ids else {}),
                **({"reasons": self.reasons} if self.reasons else {}),
                **({"details": self.details} if self.details else {})}


# ── gold_add ─────────────────────────────────────────────────────────
#: 传输/审计用的元数据，**不属于金标内容**，一律不进 `expected`。
#: `question` 是路由分流用的（2026-09-18 加）；`client_ts`/`dwell_ms` 是量
#: 人裁耗时的（事件自己的 `ts` 是收割时间，量不出来）。
#: 走 `return p` 那条兜底分支的 kind（如 `n_body_slots`）会把 payload 原样
#: 透传，不剔掉的话这些键会混进金标——实测 `{"n_slots": 21, "question": ...}`。
_META_KEYS = ("question", "client_ts", "dwell_ms", "t")


def _expected_of(e: Event) -> dict:
    """事件 payload → 金标 expected。不同 kind 的金标内容不同。"""
    p = {k: v for k, v in e.payload.items() if k not in _META_KEYS}
    if e.kind == "vision_check":
        # 看图结论（overview#428）：模型判的放行字对不对。`source` 已体现在 label_origin，不进 expected。
        return {k: p[k] for k in ("v", "char", "shown", "judge", "note", "group", "ref") if p.get(k)}
    if e.kind == "verdict":
        return {"verdict": p.get("verdict")}
    if e.kind == "band":
        return {"band": p.get("band")}
    if e.kind == "border_class":
        # 上下端是**两个独立的问题**（列图上端框墨形态 / 下端框墨形态），
        # 列清理台一次裁两个，各自的答案在 `top_class` / `bot_class`。
        # 2026-09-18 之前这里只取 `border_class` 一个键，两个独立答案被整个丢掉
        # ——实测 bxgb column-warp 分片 31 条里 `top_class` 出现 0 次，
        # 全靠前端顺手多塞的拼接串 `"top=clean,bot=clean"` 兜住语义。那是巧合
        # 不是设计：串里 `bot=-` 表示「这一端没裁」，机器要靠解析字符串才知道。
        # 现在三个键都留：拼接串保持向后兼容（旧评测在读它），两个独立键是正解。
        # 阶段二拆成 `column_warp.column.end_class_top/bottom` 两个 question 之后，
        # 拼接串退役。
        out = {"border_class": p.get("border_class") or p.get("verdict")}
        for k in ("top_class", "bot_class"):
            if p.get(k):
                out[k] = p[k]
        return out
    if e.kind == "not_a_char":
        return {"quality": "not_text"}
    if e.kind == "confirm" and p.get("v") == "damaged":
        # 原图破损、字形不可辨（2026-09-19 用户定）。`quality="damaged"` 是
        # **第五档**，与既有四分类（clean / truncated / contaminated / not_text）
        # 并列：那四档说的是「切分/取块把图弄坏了」，这一档说的是**原刻就残**，
        # 切分再准也救不回来——归因不同，不能混进 contaminated。
        #
        # `guess` 是人看图后「最像的那个字」，可空。它**不是** `shape`：
        # shape 进字形库，guess 只进金标与文本层的括注 `□（？塊）`。
        # 形都不全，拿它当刻例会把破损形钉死成那个字（glyphdb_admit 本来就
        # 只认 v=="confirm"，这里再记一笔口径）。
        out: dict = {"quality": "damaged"}
        if p.get("guess"):
            out["guess"] = p["guess"]
        if p.get("note"):
            out["note"] = p["note"]
        return out
    if e.kind == "confirm" and p.get("v") == "seg_defect":
        # 切分缺陷：quality 沿用 char-segmentation/instances 的四分类
        # （clean / truncated / contaminated / not_text），不另造词。
        # 字形若已填也一并留着——人看图时顺手认出的字不该丢。
        out = {"quality": p.get("quality") or "contaminated"}
        if p.get("defect"):
            out["defect"] = p["defect"]
        if p.get("shape"):
            out["shape"] = p["shape"]
        # `note` 要留住（2026-09-06）：四分类只说「这块图脏」，说不出**怎么脏**。
        # 夹注段卡标的缺陷（少格 / 多格 / ab 分错边）全靠它区分——丢了这一行，
        # 金标里就只剩一个 contaminated，将来没法按缺陷类型归因，也没法回查是哪一段。
        if p.get("note"):
            out["note"] = p["note"]
        return out
    if e.kind == "recrop":
        return {"old_bbox": p.get("old_bbox"), "corrected_bbox": p.get("new_bbox") or p.get("corrected_bbox")}
    if e.kind == "cutline":
        # 粘连格线的理想切点。verdict：moved（拖到 y）/ ok（现切点就对，y == y_old）/
        # overlap（上下字重叠，切在哪都伤字，y 是折中位置）/ idk（拿不准 → uncertain）。
        # 坐标是现役 Step2 列图（col_h 一并记，换了矫正就能察觉）。
        # tags：干扰因素（stain 污点在分界处 / border 界行或版框压进裁片 / residue 邻字残墨 / other），
        # 用户 2026-09-05 裁完第一批点名的两类特殊情况；评测里分开报，不混进像素误差。
        # polyline：折线模式下人点的点 [[x, y], …]（列图坐标）；y 仍是折线的平均高，直线口径的评测照用。
        # cand：verdict == "cand" 时**算法候选里被人选中的那一种**（straight / seam_narrow /
        # seam_wide）。这是攒给下游打分函数的样本——哪条缝被人看上了，比 y 更能说明问题
        # （2026-09-10）。
        # char_above/below：**整理本在这一位印的字**（v2_align 的 `ref`）。
        # shape_above/below：v2 定字认的刻本形（`shape`）。两者不同即一次转换。
        # ⚠️ 2026-09-13 之前 `char_*` 存进来的其实是 `shape`（卡片取错了字段，
        # 标签却写着「整理本期望」）——那之前的历史事件里 `char_*` 要按 shape
        # 理解，且没有 `shape_*` 位。回读老金标做统计时别把两段混着算。
        return {k: p[k] for k in CUTLINE_KEYS if k in p and p[k] not in (None, "", [])}
    if e.kind == "border_offset":
        # 整页下版框坐标金标（`page_bottom_cards`）。verdict：moved（两端
        # 拖到 y_left/y_right）/ ok（现役线位置就对，等于 c.y_left/y_right）/
        # no_line（这页版框太淡看不出线）。两端各自可调（2026-09-12 改，
        # 起初只给整体平移，改不了现役斜率本身探错的情况）——两点坐标带
        # 齐斜率信息，不是单一偏移量。
        #
        # ⚠️ **以 `y_left_abs`/`y_right_abs`（原图绝对坐标）为准**
        # （用户 2026-09-13 定："坐标应该只基于原始图片"）。`y_left`/`y_right`
        # 是相对通栏带 `crop_top` 的，而 crop_top 由**算法输出**算出来——算法
        # 一改，历史金标的绝对位置就整体漂移：vol02/161 实测偏 83.2px（标注
        # 之后加了 `_fix_wild_angle` 角度护栏，恰好改动了该页下版框），人标
        # 对的线被换算到纯白处。同一个坑 09-12 那批已经栽过一次。相对坐标
        # 与 crop_top 仍一并存下，只为排查历史问题，**不要拿它当基准**。
        keys = ("y_left", "y_right", "y_left_abs", "y_right_abs", "crop_top", "verdict")
        return {k: p[k] for k in keys if k in p and p[k] not in (None, "")}
    if e.kind == "inverted_band":
        return {k: p[k] for k in ("verdict", "rules") if p.get(k) not in (None, "")}
    if e.kind == "head_raise":
        # 列级抬头精标（overview `Step3-逐字切分/03-抬头综合优化.md`）。三件事
        # 一张卡：`raised` 这一列是不是抬头 / `n_raised` 抬高几格 / `head_cut`
        # 首字有没有被切掉。
        #
        # **`head_cut` 不是抬头的属性**，是顺带收的丢字维度：vol02 p11 c4/c5
        # 的首字「御」被 Step3 整个切在格外，而 Step9 渲染出来的文本读着通顺、
        # 不报阙文，**丢字在文本层完全看不见**，这是目前唯一能量到它的入口。
        # 别为它单开一轮标注。
        #
        # `n_raised` 只在 `raised == "yes"` 时有意义；判 no 的列不写这个键，
        # 免得金标里躺着一堆 `n_raised=0` 的假数据污染分布统计。
        keys = ("raised", "n_raised", "head_cut", "note")
        out = {k: p[k] for k in keys if k in p and p[k] not in (None, "")}
        if out.get("raised") != "yes":
            out.pop("n_raised", None)
        return out
    return p


try:   # 拆分 P5 挪去 cv gold.store（pipeline 读人裁也用）
    from .._cv import gold_store_verdict_store as verdict_store  # noqa: E402,F401
except (ImportError, AttributeError):   # cv 还没合 P5（gold.store 里没有）：同一口径
    def verdict_store():
        from .._cv import GoldStore, verdicts_root
        return GoldStore(verdicts_root())


# 切线事件写进 touching-cuts 的全部键（正本在 gold/atomic.py，导入/导出也用它整组替换）。
from ..gold.atomic import CUTLINE_KEYS, merge_expected  # noqa: E402


def label_origin_of(e: Event) -> str:
    """金标来源：看图结论（`payload.source="vision"`，overview#428）→ `vision`，评测按来源分层报；
    其余按 level 认人裁（`levels.is_human_truth`：level=ai 的 actor=user 事件不再算 human，没写 level 的老事件仍按旧口径当人裁），
    align→align，其余 model。"""
    if (e.payload or {}).get("source") == "vision":
        return "vision"
    from .levels import is_human_truth
    if is_human_truth(e):
        return "human"
    return "align" if e.actor == "align" else "model"


def superseded_by_source(old: GoldItem, new: GoldItem) -> bool:
    """`old` 是换图源前旧页表上的裁决、`new` 是新页表上同号格的：旧条目已标 stale，新条目锚里带了页表 rev，
    且与旧条目的不同（旧条目多半没记 rev）。这时新条目另立，不合并（GUJI-748）。"""
    return (old.status == "stale" and new.anchor.source_rev is not None
            and old.anchor.source_rev != new.anchor.source_rev)


def gold_add(events: list[tuple[Event, Destination]], store: GoldStore | None = None,
             why: str = "", dry_run: bool = False) -> ConsumeResult:
    store = store or verdict_store()
    res = ConsumeResult("gold_add", n_events=len(events))
    by_shard: dict[str, list[GoldItem]] = {}
    cutline_ids: dict[str, set[str]] = {}       # shard → 本批由切线事件产生的 item id
    for e, d in events:
        if is_ai_negative(e):           # AI 判「不对」不是人裁，不进 instances 金标（CV4 12-21）
            res.skipped += 1
            continue
        # `confirm` 事件同时路由给 glyphdb_admit 与这里：定字那部分归前者，
        # 切分缺陷那部分归这里。不分流的话，每条定字都会往 instances 金标里
        # 塞一条没有 quality 的空条目。
        if e.kind == "confirm" and e.payload.get("v") not in ("seg_defect", "damaged"):
            # `damaged`（原图破损）与 `seg_defect` 一样要落进 instances 金标：
            # 两者答的都是「这块图能不能用」，只是归因不同（原刻残 vs 切分坏）。
            res.skipped += 1
            continue
        if not d.shard:
            res.skipped += 1
            res.errors.append(f"{e.id}: 路由没给 shard")
            continue
        t = e.target
        expected = _expected_of(e)
        if e.kind == "cutline" and d.shard.endswith("/side-rule"):
            # 同一条切线事件路由到上游 side-rule 时，金标语义变成「这一格有界行残余」，
            # 不带切点字段（那是 touching-cuts 的事）。
            expected = {"side_rule": True, "note": e.payload.get("note") or "切线卡片：界行/版框压进裁片"}
        item = GoldItem(
            id=t.key,
            anchor=Anchor(book=t.book, page=t.page, col=t.col, slot=t.slot,
                          **(t.anchor or {})),
            expected=expected,
            label_origin=label_origin_of(e),
            stratum=e.payload.get("stratum"),
            stratum_weight=e.payload.get("stratum_weight"),
            status="uncertain" if (e.payload.get("verdict") in ("idk", "uncertain")
                                   or (e.kind == "vision_check" and e.payload.get("v") == "unsure"))
            else "active",
            source_events=[e.id],
        )
        if d.extra:
            item.input = {**item.input, **d.extra}
        by_shard.setdefault(d.shard, []).append(item)
        if e.kind == "cutline" and not d.shard.endswith("/side-rule"):
            cutline_ids.setdefault(d.shard, set()).add(item.id)
    for shard, items in by_shard.items():
        if dry_run:
            # 试算要和真消费口径一致：内容相同的不算「更新」，否则试算说会改 2 条、
            # 真跑却改 0 条，人会以为消费没生效。
            have = {i.id: i.expected for i in store.list(shard)}
            res.added += sum(1 for i in items if i.id not in have)
            res.updated += sum(1 for i in items
                               if i.id in have and have[i.id] != i.expected)
            continue
        # ⚠️ **合并 expected，不整体替换**（2026-09-04）。
        #
        # 同一个字位可能既有 v1 时代的金标（带 review_verdict / layout /
        # defect / healed 等字段），又有新的人裁事件。人裁说的只是「切分
        # 质量是 truncated 还是 clean」，凭什么把别人记的字段一起抹掉？
        # 实测：vol01:22:9:2 被人裁事件覆盖后，v1 的四个字段全没了，
        # `verify_gold_migration` 当成数据丢失报错——**报得对**。
        #
        # 所以按 id 取回旧 expected 打底，新值覆盖同名键，其余保留。
        prev = {i.id: i for i in store.list(shard)}
        fresh: set[str] = set()
        for it in items:
            old = prev.get(it.id)
            if old is None:
                continue
            if superseded_by_source(old, it):
                # 换图源（GUJI-748）：同一个 id 的旧条目是旧页表上的另一格（已标 stale），不拿它打底——
                # 旧 expected／input 里的旧图字段、旧 source_events 一样也不能并进新格的裁决
                fresh.add(it.id)
                continue
            # 切线重裁：旧判定的几何字段**整组丢掉**，只保留非切线的遗留字段
            # （gold/atomic.py；2026-09-14 实锤：drift 重标改判 ok 的事件不带 polyline，
            # 旧坐标系折线原样留在 expected 里——评测优先读折线，等于金标没修。24 条）。
            it.expected = merge_expected(shard, old.expected, it.expected,
                                         atomic=it.id in cutline_ids.get(shard, ()))
            # `input` 同理：v1 条目把 seed / 载体信息记在这里，人裁事件不带
            # 这些字段，直接写就会把它们清空（upsert 是整体替换）。
            it.input = {**(old.input or {}), **(it.input or {})}
        a, u = store.upsert(shard, items, why or "由人裁事件自动落入", fresh=fresh)
        res.added += a
        res.updated += u
    return res


# ── 未实现的两个（显式报错，不静默吞事件）───────────────────────────
# `_unmojibake` 正本已搬到 `feedback/mojibake.py`（2026-09-27，H 道普查乱码时把
# 这份逻辑与 `is_legal_shape` 校验收在一处，供写入口/读取处共用）；这里保留同名
# 别名，不改调用点。
from .._cv import unmojibake as _unmojibake  # noqa: E402


def _occluded_lookup(book: str, page: int):
    """(book, page) → 该页遮挡格集合 {(col, slot, sub)}；读不到产物/原图 → 空集（不拦）。

    判据与 `seed_admit` 的 `occluded_gate` 同源（`steps.occlusion.page_occluded`，参数也取
    该书 `seed_admit` 的解析结果）；书级关了 `occluded_gate` 的就不拦。

    `glyphdb_admit` 调用期间同一册的 ctx 与参数只建一次（`_OCC_BOOKS`，2026-10-21）：解析 seed_admit
    参数要给整个 glyph.db 算人裁指纹，原来逐页重算，rebuild 后补放 1180 条人裁（711 页）这一项占
    95%（约 130 s）。遮挡判据只用册配置与 `occluded_*` 几个字段，补放进库改不了它们。"""
    try:
        books = _OCC_BOOKS.get()
        got = books.get(book) if books is not None else None
        if got is None:
            from .._cv import steps as _steps_registered  # noqa: F401  注册 Step
            from .._cv import load_book
            from .._cv import STEPS, RunContext
            from .._cv import ImageCache
            from .._cv import ProductStore
            ctx = RunContext(load_book(book), ProductStore(), ImageCache(), log=lambda *_: None)
            got = (ctx, ctx.params_for(STEPS.get(DECIDE_NEW) or STEPS[DECIDE_OLD]))
            if books is not None:
                books[book] = got
        ctx, p = got
        if not p.occluded_gate:
            return set()
        from .._cv import page_occluded
        return set(page_occluded(ctx, page, p))
    except Exception:
        return set()


def _migrated(e: Event) -> bool:
    """换图源时由旧事件迁来的副本（锚里记了 `migrated_from`）。"""
    a = e.target.anchor
    return isinstance(a, dict) and bool(a.get("migrated_from"))


def glyphdb_admit(events, db_path: str | None = None,
                  dry_run: bool = False, binarize: bool = True,
                  occluded_of=None, bindings_of=None, ts_of=None, **kw) -> ConsumeResult:
    """`confirm` 事件 → GlyphDB 进库（2026-09-04 接入，此前是桩）。

    这是审查闭环的最后一环：控制台裁决 → Event → 路由 → 这里写库。
    此前只能手动跑 `seed-ingest`，人裁结果与控制台脱节。

    ## 只有字形（2026-09-26）

    事件的 `shape` 进字形索引（`glyphs` / `exemplars` / `GlyphMatcher`），也进 `admissions.char`
    与 `instances.semantic`。2026-09-04 起曾分「字形 / 释读」两值写，用户 2026-09-26 定取消读法、
    所有地方只用字形；老事件里的 `reading` 不再读。

    `not_a_char` / `skip` / `damaged` 事件不进库（判非字 / 存疑跳过 / 原图破损
    认不出）。三者都靠 `payload.v != "confirm"` 被下面那句过滤挡在外面。
    图块从 v2 的 `char_patch` 缓存取——那正是被裁决的那张图。

    ## 印章遮挡格一律不入库（2026-09-30，H-seal）

    用户 09-30：遮挡块里的格**一律**不入字形库。事件的 `no_glyph_lib` 靠前端默认值带出来，
    实测 vol03 p3 有 8 格遮挡格的「确认」事件带的是 false，于是进了库。所以这里不信事件：
    格落在遮挡块里（`occluded_of(book, page)`，缺省 `_occluded_lookup`，与 seed_admit 同一判据）
    就当 `no_glyph_lib` 处理，计入 `res.no_lib` 与 `res.occluded`。

    ## 图块按绑定取现格（2026-10-21，规范 §9 F-10）

    事件的格键是裁决当时的编号。裁完即消费时它就是现格；补消费积压时页可能已经重切过，
    格号顺移（`bindings` 判 `rebound`）的按原键取图会拿到邻格。所以取图前查绑定
    （`bindings_of(book, page)` → `{event_id: 绑定行}`，缺省 `_bindings_lookup`）：
    `usable` 给出现格号就按它取字块；判不该采信（待审、作废、裁于现行切分之前且无锚）的
    不取图、不进库，计入 `res.unbound`（不是错误，照常记账——与读者经绑定丢掉它同口径）；
    这页没有现行切分产物、或查不到这条事件的绑定，照旧按原键。库里的 id 仍用原格键，读者经
    `rebind_library_shapes` 换到现格（同一口径）。

    ## `no_glyph_lib`：选字正常裁决，但这张图不建库（2026-09-09）

    字形有些无法修复的噪声（污墨、裂纹等），人仍能认出字、正常选字，但**这张
    图不该进字形匹配索引**——写进去等于让污染样本参与以后所有形近字的比对。
    审查卡片上勾了这个复选框的事件带 `no_glyph_lib=true`：照常算已裁决（不
    进 `res.skipped`/`res.errors`，不是错误），只是跳过 `admit_instance` 这
    一步，不落 `glyphs`/`exemplars`/matcher 索引。

    ## ⚠️ v2 的 id 必须加前缀，否则会污染 15332 条已有记录

    v1 的 `book:page:col:idx`（idx 从 0、含 margin 格）与 v2 的
    `book:page:col:slot`（slot 从 1）**长得一模一样但指的不是同一格**。
    实测 vol01/24 c1：库里 `vol01:24:1:2` 是「每」，v2 的 `1:2` 是「書」，
    整体差一格——170 个同 id 命中里 **0 个一致**。不隔离就是把 v1 的记录
    按 v2 的口径改写。所以 v2 事件一律以 `v2:` 开头存库，跟 v1 分居两个
    命名空间；将来要合并得先做真正的重键（阶段 B2），不是靠巧合对齐。
    """
    res = ConsumeResult("glyphdb_admit", n_events=len(events))
    # 换图源迁过来的人裁（锚带 `migrated_from`，doc/design/殿本换图源-siku-qiefen-v2.md）不进库也不撤票：
    # 同一条人裁当初的原事件已经进过库，再进一次就重复了，`human_verdicts_fingerprint` 也会跟着变。
    events = [(e, d) for e, d in events if not _migrated(e)]
    _held = [(e, d, _w) for e, d in events for _w in [_held_by_stop(e)] if _w]       # 停落名单／暂缓批命中（读不出也算）：不入库也不撤刻例，事件留着等撤行
    if _held:
        _ids = {id(e) for e, _d, _w in _held}
        events = [(e, d) for e, d in events if id(e) not in _ids]
        for _e, _d, _w in _held:
            _count_held(res, _w)
        res.retry_ids.extend(e.id for e, _d, _w in _held)      # 不记已消费，撤行后下一趟再做
    # 撤票（2026-10-26）：同一格人裁过几次以最后一次为准——后来判切坏／非字／破损的，库里更早的人裁刻例要撤。
    withdraws = [(e, d) for e, d in events
                 if (e.kind == "not_a_char" or (e.kind == "confirm" and e.payload.get("v") in _WITHDRAW_V))
                 and counts_as_pin(e) and not is_ai_negative(e)]
    # 看图结论（`source="vision"`，overview#428）不进库：字形库只收人定的字，模型判错一个就钉死
    # 一个错范本。口径见 `feedback.levels.counts_as_pin`（码位统一／乱码还原这类人裁的机械更正照旧进）。
    admits = [(e, d) for e, d in events
              if e.kind == "confirm" and (e.payload.get("v") or "confirm") == "confirm" and counts_as_pin(e)]
    # 放行格回库（`ops/lib_backfill.py`，2026-11-17）：机器刻例的事件带 `backfill` 标，可以重放。
    # `db sync` 遇到两边都改了字形库会取库里的、让本地新事件重新消费一遍；没有这一支，本机刚回的库就丢了。
    backfills = [(e, d) for e, d in events if _is_backfill(e)]
    res.skipped = len(events) - len(admits) - len(backfills)   # 撤票也不进库，照旧算跳过；真撤了刻例另计 withdrawn
    if not admits and not withdraws and not backfills:
        return res
    if dry_run:
        res.added = len(admits) + len(backfills)
        return res

    from .._cv import GlyphDB
    from .._cv import glyph_db_path
    from .._cv import ImageCache

    db = GlyphDB(str(glyph_db_path(db_path)))
    cache = ImageCache()
    occ_of = occluded_of or _occluded_lookup
    occ_memo: dict = {}
    occ_tok = _OCC_BOOKS.set({})
    try:
        if admits or withdraws:
            _admit_events(res, admits, db, cache, occ_of, occ_memo, binarize, bindings_of or _bindings_lookup,
                          withdraws=withdraws, ts_of=ts_of or _EventTs(events))
        if backfills:
            _admit_backfills(res, backfills, db, cache)
        return res
    finally:
        _OCC_BOOKS.reset(occ_tok)
        db.close()          # 原先不关、GC 时才关（12-07 查 ResourceWarning）；入库／撤例各自已提交，close 不改语义


def borrowed_clash(db, db_id: str) -> bool:
    """``db_id`` 已是库里借来的别书刻例（``borrowed`` 表）。实例 id 是 ``v2:<册>:页:列:格``、不带书，
    借库的书与被借的书册号相同（汉书 01 借史記，史記也有 01）时同一个 id 指两本书的两格：照常进库会把
    借来那例的字改成本书的字、图仍是别书那格（贴错图），本机库里本书刻例又因 id 在 ``borrowed`` 表里导不出去
    （汉书 01 回库 3,415 格撞 68 格，GM2 11-28）。撞号的一律不进，等实例 id 带书再说。"""
    try:
        return db.conn.execute("SELECT 1 FROM borrowed WHERE instance_id=?", (db_id,)).fetchone() is not None
    except Exception:      # noqa: BLE001 —— 没有 borrowed 表＝没借库
        return False


def cv_handles_borrow_clash() -> bool:
    """装的 cv 自己会处理借库同号（cv #1989，v0.9.13 起）：``admit_instance`` 遇 ``borrowed`` 表里的同号先摘掉
    借来那份、本书例照本格图进库，``set_book_edition`` 不并借来的字头与来源。是这样时本书回库／改判的同号格照常进，
    不再「同号一律不进」；旧 cv 上照旧跳过（进了会贴错图）。按 cv 里有没有摘借来那份的函数判，不按版本号（dev 安装的
    版本号不准）。"""
    try:
        from .._cv import clustering_glyph_db
        return hasattr(clustering_glyph_db, "_drop_borrowed_instance")
    except Exception:      # noqa: BLE001
        return False


def clash_blocks(db, db_id: str) -> bool:
    """这一格因与借来的别书刻例同号而不能进库：同号且装的 cv 不会自己摘掉借来那份。"""
    return borrowed_clash(db, db_id) and not cv_handles_borrow_clash()


def _is_backfill(e: Event) -> bool:
    p = e.payload or {}
    return e.kind == "confirm" and p.get("source") == "auto" and bool(p.get("backfill")) \
        and (p.get("v") or "confirm") == "confirm"


def _backfill_meta(p: dict) -> dict:
    """回库事件 payload → 入库证据。新事件的 OCR 通道在 `ocr_channel`（`payload.channel` 是来源 channel，值如 script）；
    老事件没有 `ocr_channel`，其 `channel` 就是 OCR 通道。证据里的键仍叫 `channel`（库内格式不动）。"""
    meta = {k: p.get(k) for k in ("channel", "tier", "verdict", "cov", "verify") if k != "tier" or p.get(k)}
    if "ocr_channel" in p:
        meta["channel"] = p["ocr_channel"]
    if p.get("seg_flags"):       # 切分旗（lib_backfill.seg_flags，只记旗不跳过）：事件重放时也进入库证据
        meta["seg_flags"] = p["seg_flags"]
    return meta


def _admit_backfills(res: ConsumeResult, backfills, db, cache) -> None:
    """放行格回库事件的重放：按事件里记的字块键从缓存取图，照 `lib_backfill.run` 同一把二值化，以
    `provenance="auto"` 进库。这一格已在库（人裁或机器）、或被撤过库的不进；缓存里没有字块的报错留着，
    到有这一册产物与字块缓存的机器上再落（`auto_admit` 不给报错的事件记账）。核验结果在事件里，重放不重核。"""
    import cv2
    from .._cv import binarize_page
    _bbm: dict = {}
    for e, _d in backfills:
        key = e.target.key[3:] if e.target.key.startswith("v2:") else e.target.key
        db_id, p = db_id_for(db, key), e.payload
        ch = p.get("shape") or ""
        if clash_blocks(db, db_id):
            res.borrowed_clash += 1
            res.skipped += 1
            continue
        if (db.conn.execute("SELECT 1 FROM admissions WHERE instance_id=?", (db_id,)).fetchone()
                or db.conn.execute("SELECT 1 FROM evictions WHERE instance_id=?", (db_id,)).fetchone()):
            res.skipped += 1
            continue
        try:
            book, pg, col, slot = key.split(":")
            slot = slot.rstrip("ab")                   # 半格的格号取数字部分
            path = cache.get(book, "char_patch", p["patch_key"])
        except Exception as exc:                       # noqa: BLE001
            res.errors.append(f"{e.target.key}: 回库事件解析不了（{exc}）")
            res.skipped += 1
            continue
        img = cv_imread(str(path), cv2.IMREAD_GRAYSCALE) if path is not None else None
        if img is None:
            res.errors.append(f"{e.target.key}: 缓存里没有字块 {p.get('patch_key')}")
            res.skipped += 1
            continue
        png = cv2.imencode(".png", binarize_page(img, edge_margin=0))[1].tobytes()
        meta = _backfill_meta(p)
        # 同上：回库事件按 u 核过一致才带框，对不上留空计数（不按格号硬取）
        _g = _box_gate_of(book, key, _bbm, (e.target.anchor or {}).get("u"))
        bb = _g.get("pack_box") if _g and _g.get("结论") == "一致" else None
        res.bbox_missing += not bb
        ok = db.admit_instance(db_id, ch, png, provenance="auto", shape=ch,
                               evidence={"event": e.id, "batch": e.batch, "source": "auto", "backfill": True, **meta},
                               page=pg, col=int(col), idx=int(slot), bbox=bb)
        res.added += bool(ok)
        res.skipped += not ok
    db.conn.commit()


_WITHDRAW_V = ("seg_defect", "not_a_char", "damaged")


class _EventTs:
    """事件 id → 写入时间 `ts`：先查本轮这批，查不到再扫一遍事件日志（只扫一次）。库里旧刻例的证据只记了事件 id。"""

    def __init__(self, events):
        self._ts = {e.id: e.ts for e, _d in events}
        self._scanned = False

    def __call__(self, event_id: str | None) -> str | None:
        if not event_id:
            return None
        if event_id not in self._ts and not self._scanned:
            self._scanned = True
            try:
                for e in EventLog().iter_all():
                    self._ts.setdefault(e.id, e.ts)
            except Exception:                    # noqa: BLE001 —— 没有事件日志就按老规矩（后消费的覆盖）
                pass
        return self._ts.get(event_id)


def _cluster_evidence(e: Event) -> dict:
    """整簇点选事件（payload.source=cluster_judge，或 payload.evidence.selection=整簇点选）入库时自带来源标记：
    selection／cluster／not_gold（用户点一簇、没逐格看图，不当逐格金标或训练标签；CV3 12-23，汉书、康熙 04 两批原先靠事后补）。"""
    from .levels import is_cluster_click
    p = e.payload or {}
    ev = p.get("evidence") if isinstance(p.get("evidence"), dict) else {}
    if not is_cluster_click(e):        # 含 text_decision 行读出来的写法：channel=cluster_judge、not_gold／extra.not_gold（12-24）
        return {}
    return {"selection": "整簇点选", "cluster": p.get("doc_id") or ev.get("gid") or "", "not_gold": True}


def _lib_newer(db, db_id: str, e: Event, ts_of) -> bool:
    """库里这一格已有**人裁**刻例、且出自比 `e` 更晚的人裁事件 → True（`e` 是旧票，不再覆盖）。

    同一格人裁过几次以最后一次为准（sheldon 2026-10-26）。此前库按**消费顺序**覆盖：补消费积压时
    更早的票后消费，就把新票压掉（vol04:143:9:16 10-24 改判 由，10-22 的 山 晚两小时才消费，库里留 山）。
    证据里查不到事件时间的老刻例按老规矩处理（后消费的覆盖）。"""
    row = db.conn.execute("SELECT provenance, evidence FROM admissions WHERE instance_id=?", (db_id,)).fetchone()
    if row is None or not is_human_prov(row[0]):
        return False
    try:
        ev = json.loads(row[1] or "{}")
    except ValueError:
        return False
    if ev.get("event") == e.id:
        return False
    ts = ev.get("ts") or ts_of(ev.get("event"))
    return bool(ts) and ts > (e.ts or "")


def _frame_on() -> bool:
    """当前工作区这部书开没开带框判据（`seg_defect.SELFCHECK_BOOKS[...]["frame"]`）。认不出书就不开。"""
    try:
        from .._cv import workspace_root
        from ..review.seg_defect import book_id_of, book_opts
        o = book_opts(book_id_of(workspace_root()))
    except Exception:                    # noqa: BLE001 —— 没有工作区（单测、离线重放）就不判
        return False
    return bool(o and o.get("frame"))


def _frame_heavy(db, shape: str, img, on: bool) -> str | None:
    """字块带框重就返回特征（`seg_defect.lib_frame_heavy`，参照＝库里同字刻例），否则 None；`on` 为假不判。"""
    if not on:
        return None
    import cv2
    import numpy as np
    from ..review.seg_defect import LIB_REF_MAX, lib_frame_heavy
    rows = db.conn.execute(
        "SELECT i.patch_png FROM exemplars e JOIN glyphs g ON g.glyph_id = e.glyph_id "
        "  JOIN instances i ON i.instance_id = e.instance_id "
        " WHERE g.char = ? AND i.patch_png IS NOT NULL LIMIT ?", (shape, LIB_REF_MAX)).fetchall()
    refs = [cv2.imdecode(np.frombuffer(bytes(r[0]), np.uint8), cv2.IMREAD_GRAYSCALE) for r in rows]
    return lib_frame_heavy(img, [r for r in refs if r is not None])


def stamp_alt_cols(sha) -> set[int] | None:
    """页状态戳 `<切分sha>[@alt<列,…>]+<字块sha>` → 判字当时改用备选切法的列集；不是戳／没有 @alt 部分 → 空集；认不出 → None。"""
    if not isinstance(sha, str) or not sha.strip():
        return None
    m = re.search(r"@alt([\d,]*)", sha)
    if not m:
        return set()
    try:
        return {int(x) for x in m.group(1).split(",") if x}
    except ValueError:
        return None


def _alt_skip(e: Event, book: str, page: int, col: int, ckey: str, rkey: str) -> str | None:
    """这一格要不要因备选切法跳过入库：要 → 原因串；不要 → None。主切法列（现在和判字当时都是主切法）逐位不变。"""
    if not _alt_gate_on():
        return None
    now_alt = rkey != ckey
    a = e.target.anchor
    stamp_cols = stamp_alt_cols(a.get("page_sha") if isinstance(a, dict) else None)
    if stamp_cols is None:                      # 没戳（旧裁定；cells_sha 步内无 @alt 后缀不算数）
        return "无页状态戳、本列现用备选切法，还原不了当时的图" if now_alt else None
    if (col in stamp_cols) != now_alt:
        return f"判字当时第 {col} 列{'用备选' if col in stamp_cols else '用主切法'}、现在{'用备选' if now_alt else '用主切法'}，当时的图取不到"
    return None


def stamp_cells_sha(sha) -> str | None:
    """页状态戳里的 Step3 切分 sha（去掉 @alt 后缀与「+字块sha」）；不是戳 → None。"""
    if not isinstance(sha, str) or not sha.strip():
        return None
    return re.split(r"@alt|\+", sha, 1)[0] or None


def _cells_drift(e: Event, book: str, page: int, bound: bool) -> str | None:
    """判字后整页切分换了版（戳里的切分 sha ≠ 现行）而这条裁决又没有按 u／绑定对回现行格 → 按格号取图会取到别格，不进库。
    切分 sha 是整页的：换了版不等于这一格变了，所以**有可用绑定（按 u 对回现行格、框与图对得上）的照常入库**；无戳的旧裁定无从比对，不在此判。"""
    a = e.target.anchor
    old = stamp_cells_sha(a.get("page_sha") if isinstance(a, dict) else None)
    if old is None or bound:
        return None
    try:
        from .._cv import ProductStore, page_state
        now = page_state(book, page, ProductStore())[0]
    except Exception:
        return None
    now = stamp_cells_sha(now)
    if now and now != old:
        return "判字后整页切分已换版、无按 u 对回现行格的绑定，按格号取图会取到别格"
    return None


def _alt_gate_on() -> bool:
    """临时闸开关：默认开；GUJI_GLYPH_ALT_GATE=0 关（只给正式修法的只读干跑用）。"""
    return _waive.refuse_off("GUJI_GLYPH_ALT_GATE")


def _admit_events(res, admits, db, cache, occ_of, occ_memo, binarize, bind_of,
                  withdraws=(), ts_of=lambda _i: None, frame_on: bool | None = None) -> ConsumeResult:
    """`glyphdb_admit` 的逐条进库（拆出来只为外面能包一层 `_OCC_BOOKS`）。按人裁时间顺序处理，同一格以最后一票为准。"""
    bind_memo: dict = {}
    seg_memo: dict = {}
    if frame_on is None:
        frame_on = _frame_on()
    import cv2
    from .._cv import binarize_page
    wd = {id(e) for e, _d in withdraws}
    for e, _dest in sorted([*admits, *withdraws], key=lambda x: replay_key(x[0])):
        if id(e) in wd:
            db_id = db_id_for(db, e.target.key)
            if _lib_newer(db, db_id, e, ts_of):
                res.superseded += 1
                continue
            row = db.conn.execute("SELECT provenance FROM admissions WHERE instance_id=?", (db_id,)).fetchone()
            if row is not None and is_human_prov(row[0]):
                from .._cv import evict_instance
                evict_instance(db, db_id, reason=f"withdrawn:{e.id}")
                res.withdrawn += 1
            continue
        from .._cv import fold_compat
        shape = fold_compat(_unmojibake(e.payload.get("shape") or e.payload.get("char")))
        if not shape:
            res.errors.append(f"{e.target.key}: 事件没有字形，跳过")
            res.skipped += 1
            continue
        if len(shape) != 1 or (ord(shape) < 0x2E80 and not is_symbol(shape)):
            # 字形不是单个汉字（乱码、拼音、多字）：进库会把垃圾字头钉进匹配索引。
            # 登记过的特殊符号（○□△…，`hanzi.symbols`）放行：人定成符号的格进库，同书同形 5-a 才匹配得上
            res.errors.append(f"{e.target.key}: 字形 {shape!r} 不是单个汉字，跳过")
            res.skipped += 1
            continue
        book = e.target.book or (e.target.key.split(":")[0] if ":" in e.target.key else "")
        if e.payload.get("no_glyph_lib"):
            res.no_lib += 1
            res.reasons[e.id] = "no_glyph_lib"
            continue
        from .levels import is_no_lib_batch
        if is_no_lib_batch(e):          # 已写入、改不了标记的批：按批名单挡（12-24）
            res.no_lib += 1
            res.reasons[e.id] = "no_lib_batch"
            continue
        if re.search(r"\.[1-9]$", e.target.key):
            # 叠格（char v0.8，圈十五＝.1 十、.2 五）：图块是整个圈，不是单字，不进字形库；确认由导出读决定表（stacked.stack_rulings）
            res.no_lib += 1
            res.reasons[e.id] = "叠格不入库"
            continue
        if _is_occluded(e, book, occ_of, occ_memo):
            res.no_lib += 1
            res.occluded += 1
            res.reasons[e.id] = "印章遮挡"
            continue
        patch_from = _bound_key(e, book, bind_of, bind_memo)
        if patch_from == NO_PRODUCTS:
            res.no_products += 1
            res.retry_ids.append(e.id)   # 没取图没入库，不能记已消费（换到有产物的机器再消费）
            continue
        if patch_from == NO_U_BIND:
            res.unbound += 1
            res.unbound_keys.append(f"{e.target.key}（u={(e.target.anchor or {}).get('u')}，现行切分绑定里没有这条事件）")
            res.skip_ids.append((e.id, "没有绑定行且 u 不在现行账"))
            continue
        if patch_from is None:
            res.unbound += 1
            res.skip_ids.append((e.id, "绑定判待审／作废／框对不上"))
            continue
        # 图块键：p{page}c{col}s{slot}[a|b]，与 Step4 落缓存时一致
        try:
            _b, pg, col, slot = patch_from.split(":")
            sub = ""
            if slot and slot[-1] in "ab":
                slot, sub = slot[:-1], slot[-1]
            ckey = f"p{int(pg):04d}c{int(col):02d}s{int(slot)}{sub}"
        except Exception as exc:
            res.errors.append(f"{e.target.key}: 键解析不了（{exc}）")
            res.skipped += 1
            continue
        from ..table_cols import is_table_col
        if is_table_col(int(col)):
            # 表格格（col≥100000）人裁先不进字形库（CV4/GM2 12-22）：表格格的字形库用法没定（线残段、一两笔字易错配），
            # 人裁照常落书文、事件原样留在库里，定了出路后重放（glyph-db rebuild／重消费）即可补入库
            res.table_hold += 1
            res.no_lib += 1
            res.reasons[e.id] = "表格格暂缓"
            res.table_hold_keys.append(e.target.key)
            continue
        from .._cv import resolve_patch_key
        rkey = resolve_patch_key(book, ckey)
        skip = _alt_skip(e, book, int(pg), int(col), ckey, rkey) or _cells_drift(
            e, book, int(pg), _has_binding(e, book, bind_of, bind_memo))
        if skip:
            # 备选切法列取图（GM2 12-22，CV0）：用户判字时看的那份切法，不一定是现行产物这份，按现行键取图会错配
            # （「第」的刻例图是「虚」）。裁决带页状态戳（anchor.page_sha，含 @alt 列）→ 判字当时这一列用的切法与现在一致才取图；
            # 不一致、或没戳的旧裁定且这列现用备选 → 还原不了当时的图，不进字形库（书文照常落），计数列清单，不猜。
            res.alt_cut += 1
            res.no_lib += 1
            res.reasons[e.id] = "备选切法闸"
            res.alt_cut_keys.append(f"{e.target.key}（{skip}）")
            continue
        path = cache.get(book, "char_patch", rkey)   # alt_cut 换列
        db_id0 = db_id_for(db, e.target.key)
        if clash_blocks(db, db_id0):
            # 与借来的别书刻例同号（且 cv 不会摘掉借来那份）：库里那张图是别书的，不能拿来当本格，也不能撤／改它（见 borrowed_clash）
            res.borrowed_clash += 1
            res.no_lib += 1
            res.reasons[e.id] = "借库同号"
            continue
        lib_png = None
        if path is None:
            # 字块缓存会被清（LRU）。这一格**已在库里**（改判）时，图块就用库里那张——
            # 字形库 08（2026-09-26）实测：缓存没了改判就一直消费失败，库里留着旧字。
            # 同号的借来刻例（别书那格，见 borrowed_clash）不能当本格旧图用：只认本书自己的实例（CV3 11-28）
            row = None if borrowed_clash(db, db_id0) else db.conn.execute(
                "SELECT patch_png FROM instances WHERE instance_id=?", (db_id0,)).fetchone()
            if row is None:
                # 缓存里没有、库里也没有：用 step4 自己的切块函数按现行产物的页图和格框现切一张（与 bindings 的
                # `_patch_renderer` 同一条路，经 RunContext.materialize；要原图在本机，没有就切不出）。
                # 全唐文 79 格就是这样一直没入库（GM2 12-23）。缺省关（GUJI_GLYPH_RENDER_FALLBACK=1 开；还没在两本书上验过，12-23 全唐文本机 cv 与册配置版本不符切不出）。
                if os.environ.get("GUJI_GLYPH_RENDER_FALLBACK", "0") == "1":
                    path = _render_patch(book, rkey, cache)
                if path is None:
                    res.errors.append(f"{e.target.key}: 缓存里没有字块 {ckey}")
                    res.skipped += 1
                    continue
            else:
                lib_png = bytes(row[0])
        import numpy as np
        img = (cv2.imdecode(np.frombuffer(lib_png, np.uint8), cv2.IMREAD_GRAYSCALE)
               if lib_png is not None else cv_imread(str(path), cv2.IMREAD_GRAYSCALE))
        if img is None:
            res.errors.append(f"{e.target.key}: 图块读不出来")
            res.skipped += 1
            continue
        # **进库的一定是二值的**（用户 2026-09-16）：字块缓存存的是灰度裁片，
        # 灰度值会干扰后续比对，而且「用哪把尺子二值化」一路推迟到每次读取
        # （`_unpng` 固定阈 128 / `normalize_patch` Sauvola，两处可能不一致）。
        # 与播种（`seed_witness`）和整页副本（`utils/binarized`）**共用同一个
        # 二值化**，保证库里那张 = 人裁看到那张 = 播种进去那张。
        if binarize and lib_png is None:          # 库里那张已是二值 canonical
            # ⚠️ `edge_margin=0`（2026-09-19）。`binarize_page` 是给**整页**用的，2026-09-17 起
            # 最外 20px 强制判纸（挡扫描纸缘的浅灰渐变）；字块只有 64×88 上下，套上去等于
            # 把四边各 20px 的笔画全抹掉，只剩中间一小块。后果：09-18/19 入库的 405 条人裁
            # 刻例 canonical 里字高只有画布 0.12（正常 0.26）、归一后笔画断成碎片，拿字位
            # 自己的图块去查库，自身相似度中位 0.43、99% 低于 0.7——人裁 7 次的「宐」在
            # 候选里根本不出现，用户反映「很多字反复审了很多遍」。整页与字块共用同一把
            # Sauvola 尺子这条纪律不变，只是纸缘留白不属于字块。
            img = binarize_page(img, edge_margin=0)
        # 带框重的字块不进库（Sheldon 2026-11-08）：人确认的字没错，但字头字脚挂着一整条版框线，进库就把框线当笔画学进去。
        # 只在开了带框判据的书（`seg_defect.SELFCHECK_BOOKS` 的 frame）判；拿库里同字刻例当参照，库里不到 SAME_MIN_REF 个照收
        # （本书仅此一例的字不缺样本）。拦下的格键与特征记进 `res.frame_heavy_keys`，反馈切分（列端框线为什么没切掉）。
        fh = _frame_heavy(db, shape, img, frame_on)
        if fh:
            res.no_lib += 1
            res.frame_heavy += 1
            res.reasons[e.id] = "框重字块"
            res.frame_heavy_keys.append(f"{e.target.key}\t{shape}\t{fh}")
            continue
        # v2 命名空间：见上面「id 必须加前缀」那节
        # 写入闸（GUJI-884）：字块图的框与书文现行格框核一次。不符：auto／ai 级不收；人裁（用户点的）先按事件里的 u 改绑到对得上的格再收，
        # 改绑也对不上的不进字形库、进「待改绑」清单（事件原样留着，点选不丢，只是暂时不当刻例）。读不到书文＝未核，记进 evidence、按批报数。
        bg = _box_gate_of(book, patch_from, seg_memo, (e.target.anchor or {}).get("u"))
        rebind_key = None
        if bg is None:
            res.box_gate_unchecked += 1
        elif bg.get("结论") == "不符":
            res.box_gate_bad += 1
            if event_level(e) == "ai":
                res.no_lib += 1
                res.reasons[e.id] = "框对不上现行格"
                continue
            rb = _rebind_by_box(book, e, bg, seg_memo, shape)
            if rb is None:
                res.no_lib += 1
                res.box_gate_pending += 1
                res.reasons[e.id] = "待改绑（框对不上，同页按框也找不到字相同的唯一格）"
                res.box_gate_pending_keys.append(f"{e.target.key}（u={(e.target.anchor or {}).get('u')}）{bg.get('原因', '')}")
                continue
            rebind_key, bg = rb[0], {**bg, "u": rb[1], "rebind_from": e.target.key}
            res.box_gate_rebound += 1
        db_id = db_id_for(db, rebind_key or e.target.key)     # 册改了名（vol01→01）库里仍挂旧号的，认旧号，不另进一份
        # 人裁改判要压过旧的人裁（2026-09-07）。admit_instance 的幂等闸只认主键：
        # 第一次裁 巳、后来改判 已，第二个事件被闸掉，库里永远是 巳——seed_admit 的
        # 人裁通道读库就跟着错，判据 E 报「存 巳 人裁 已」（29:4:19、80:5:7；更早
        # 蠹、32:7:10 也是它）。所以：库里已有**人裁**记录且字不同 → 撤旧再进。
        # 机器进的（provenance 非 human）本来就该被人裁覆盖，同样撤。
        prev = db.conn.execute(
            "SELECT a.provenance, a.char, g.char FROM admissions a "
            "  LEFT JOIN exemplars e ON e.instance_id = a.instance_id "
            "  LEFT JOIN glyphs g ON g.glyph_id = e.glyph_id "
            " WHERE a.instance_id = ?", (db_id,)).fetchone()
        if _lib_newer(db, db_id, e, ts_of):
            res.superseded += 1
            res.reasons[e.id] = "已有更晚人裁"
            continue
        # 已撤的样本不被重放收回来（GM4 12-23，脉经 2:64:3:18a）：provenance=human_revoked_<日期> 的格，不能让下面 upgrade 把它当
        # 「机器刻例升人裁」撤了重进。比的是时刻：库里 evictions 有这一格的撤例时刻（`at`）就用它——事件 ts 晚于撤例时刻才可能重进
        # （同日先撤后裁放行、先裁后撤挡住）；没有撤例时刻时退到日期：事件日早于撤销日的挡、晚于撤销日的放行，**同日**的取不到时刻，
        # 不自动入库也不丢，记进 `res.revoked_hold` 列清单。
        if prev is not None and str(prev[0] or "").startswith(REVOKED_PROV_PREFIX):
            day = str(prev[0])[len(REVOKED_PROV_PREFIX):]
            ev_ts = str(e.ts or "")
            ev_day = re.sub(r"\D", "", ev_ts)[:8]
            row = db.conn.execute("SELECT at FROM evictions WHERE instance_id = ? ORDER BY at DESC LIMIT 1", (db_id,)).fetchone()
            at = str(row[0]) if row and row[0] else ""
            if at and ev_ts and re.sub(r"\D", "", at)[:8] == day:
                blocked = re.sub(r"\D", "", ev_ts)[:14] <= re.sub(r"\D", "", at)[:14]
                hold = False
            elif not ev_day or not day.isdigit() or ev_day < day:
                blocked, hold = True, False
            elif ev_day == day:
                blocked, hold = True, True
            else:
                blocked = hold = False
            if blocked:
                res.skipped += 1
                res.reasons[e.id] = "已撤样本同日待核" if hold else "已撤样本"
                if hold:
                    res.revoked_hold.append(f"{e.target.key}\t{shape}\t{e.id}\t{ev_ts}")
                continue
        # 只有 evictions 行的撤销（没有 human_revoked_ 来路，如只退样本时删了 admissions／别的撤例）：同一个「撤没撤」判法
        # （ops.glyph_evicted.evicted_now）——入库时刻不早于撤例时刻就算在库；字空且原因空的行不算撤销（升级／重入记账留下的，
        # 四庫 13 格、脉经千）；带 restored 的不算。撤了而且事件不晚于撤例时刻的，挡住（旧事件不收回已撤的）。
        if prev is None or not str(prev[0] or "").startswith(REVOKED_PROV_PREFIX):
            ev_row = db.conn.execute(
                "SELECT at FROM evictions WHERE instance_id = ? AND ((char IS NOT NULL AND char != '') OR (reason IS NOT NULL AND reason != '')) "
                "AND COALESCE(reason, '') NOT LIKE '%restored%' ORDER BY at DESC LIMIT 1", (db_id,)).fetchone()
            if ev_row and ev_row[0]:
                adm_row = db.conn.execute("SELECT admitted_at FROM admissions WHERE instance_id = ?", (db_id,)).fetchone()
                at_s, adm_s = str(ev_row[0]), str((adm_row or [""])[0] or "")
                in_lib = bool(adm_s) and adm_s >= at_s
                ev_d = re.sub(r"\D", "", str(e.ts or ""))[:14]
                if not in_lib and ev_d and ev_d <= re.sub(r"\D", "", at_s)[:14]:
                    res.skipped += 1
                    res.reasons[e.id] = "已撤（撤例行）"
                    continue
        # 来源按事件 level 写（GM2 12-22，接 CV3 草稿；脉经 v2:6:40:9:14「十」被 AI 看图标成「干」却记成 human 的根因）：
        # level=ai → provenance=auto（同 glyph_audit 改标路径）；其余（human、会员票、`user`、来源不明）一律仍按 human，不降级。
        # AI 级不覆盖库里已有的人裁刻例（同字不动、异字不改判），记 ai_skip_human。只管新入库，旧刻例不动。
        # `counts_as_pin` 已保证 level 非 None；payload 没写 level 靠批次表认成 human 的单列计 no_level。
        lv = event_level(e)
        prov = "auto" if lv == "ai" else "human"
        if prov == "human" and (e.payload or {}).get("level") not in ("human", "ai"):
            res.no_level += 1
        if prov == "auto":
            if prev is not None and is_human_prov(prev[0]):
                res.skipped += 1
                res.ai_skip_human += 1
                res.reasons[e.id] = "AI不覆盖人裁"
                continue
        if prov == "auto" and _ai_variant_pool_on():
            # 只有 AI 看图、没有人裁的同义异体字不入刻例（CV4 18:51Z，CV0 18:52Z 同意；与用户定的「同义异体只按字形判」一致，等 GUJI-878）：
            # 进待核池——书文照常落，只是不进字形库；`res.reasons[e.id]` 记原因，`res.variant_pool` 计数。可撤，只管新增，存量不动
            from ..variant_pool import has_variant_partner
            if has_variant_partner(shape):
                res.no_lib += 1
                res.variant_pool += 1
                res.reasons[e.id] = "同义异体AI看图待核池"
                continue
        ai_basis = None
        if prov == "auto":
            from ..ai_evidence import ai_evidence, pool_on
            ai_basis = ai_evidence(e.payload, shape, e.batch)
            if ai_basis is None and pool_on():
                # AI 只看图、没有文意／整理本同字／机器首选同字的依据：不入刻例（书文照常按原规矩落／待审）；`GUJI_AI_VISION_POOL=0` 恢复旧行为
                res.no_lib += 1
                res.ai_vision_pool += 1
                res.reasons[e.id] = "AI只看图无其他依据不入刻例"
                continue
        # 机器播种的刻例只有 exemplars、没有 admissions 行（库里 9 成刻例如此），`prev` 以 admissions 起头看不见它：
        # 人裁改判成别的字时，旧字头下的刻例留着，同一张图同时算两个字的刻例（史記 70 例：史／經、告／竣 等 cov 并列、
        # 上下文 margin = 0，放行全卡住，2026-11-03）。所以另按 exemplars 查一遍字头不同的旧刻例。
        stale = db.conn.execute(
            "SELECT 1 FROM exemplars e JOIN glyphs g ON g.glyph_id = e.glyph_id "
            " WHERE e.instance_id = ? AND g.char != ?", (db_id, shape)).fetchone()
        # 同字的机器刻例要升成人裁（GUJI-764，2026-11-09）：库里已有 provenance 非 human 的同字记录时，
        # admit_instance 的主键幂等闸会把人裁挡掉（记 skipped），库里仍是 auto。所以同字也撤旧再进；
        # 但这是「升级」不是「撤库」，撤例审计行要删掉，否则后面 glyph_store_sync 把它当成这一格被撤过。
        upgrade = (prov == "human" and prev is not None and not stale and prev[1] == shape and prev[2] == shape
                   and not is_human_prov(prev[0]))
        _reinsert_evict_ids = None
        if stale or upgrade or (prev is not None and (prev[2] != shape or prev[1] != shape)):
            from .._cv import evict_instance
            # 先撤后插不留新撤例行：这格重入成功就是「改判/升级/已撤重入」，不是撤库；evict_instance 顺手记的
            # 「字空或原因空、时刻=现在」撤例行晚于促成重入的人裁，会让推库闸和入库步把这格判成「撤后没有新人裁」（脉经千 12-23）。
            # 记下事前已有的撤例行，admit 成功后把新增的删掉；admit 没成功则保留（那是真撤）。
            ev_before = {tuple(r) for r in db.conn.execute(
                "SELECT char, reason, at FROM evictions WHERE instance_id = ?", (db_id,)).fetchall()}
            evict_instance(db, db_id)
            _reinsert_evict_ids = (db_id, ev_before)
            res.updated += 1
        # 同一格的机器副本（2026-09-25）：播种按 `<book>:p:c:s` 进库，人裁按
        # `v2:<book>:p:c:s` 进库，两者都是 v2 slot 坐标、是同一格。人裁到了就撤
        # 机器那份——不撤的话，人改判后机器那份带着旧字继续当刻例（北行实测已有
        # 17 格两份并存，碰巧都同字）。v1 来源（四庫 vol01 的 idx 坐标）同名不同格，不动。
        twin = db_id[3:]
        twin_src = twin.split(":", 1)[0]
        if db.conn.execute(
                "SELECT 1 FROM admissions a JOIN instances i USING(instance_id) "
                "  LEFT JOIN sources s ON s.source_id = i.source_id "
                " WHERE a.instance_id = ? AND NOT (" + HUMAN_PROV_SQL.format(col="a.provenance") + ") "
                "   AND COALESCE(s.pipeline_version, '') != 'v1'",
                (twin,)).fetchone() and twin_src != "v2":
            from .._cv import evict_instance
            evict_instance(db, twin)
            res.updated += 1
        # 切分旗（一框吞两字 tall_box、划痕 scratch_suspect）：**只记进 evidence，人裁照常入库、照常有效**（CV0 12-24；
        # 判据全调 cv，同 ops.lib_backfill.seg_flags）。读不到页产物或装的 cv 太旧就不记
        sf = _seg_flag_of(book, patch_from, seg_memo)
        # 框只在核过切分版本一致时取（CV0 12-28）：书文这格 u 对得上、框对得上（或已按框改绑）；
        # 票在旧切分上点的、格号已挪的，按格号硬取会拿到别的格的框，留空计数
        bb = (bg or {}).get("pack_box") if bg and (bg.get("结论") == "一致" or bg.get("rebind_from")) else None
        res.bbox_missing += not bb
        ok = db.admit_instance(
            db_id, shape, cv2.imencode(".png", img)[1].tobytes(),
            provenance=prov, shape=shape,
            evidence={"event": e.id, "batch": e.batch, "ts": e.ts,
                      "conversion": bool(e.payload.get("conversion")),
                      "shape": shape, "level": lv, **_cluster_evidence(e),
                      **({"seg_flags": sf} if sf else {}), **({"ai_basis": ai_basis} if ai_basis else {}),
                      **({"u": bg["u"], "vol": patch_from.split(":")[0]} if bg and bg.get("u") is not None else {}),
                      **({"rebind_from": bg["rebind_from"]} if bg and bg.get("rebind_from") else {}),
                      **({"box_gate": "未核"} if bg is None else {})},
            bbox=[float(x) for x in bb] if bb else None,
            **_page_col_idx(e))
        if ok and _reinsert_evict_ids:
            _rid, _before = _reinsert_evict_ids
            for r in db.conn.execute("SELECT char, reason, at FROM evictions WHERE instance_id = ?", (_rid,)).fetchall():
                # 改判成别的字时旧字的撤例行是真审计（glyph_store_sync 删旧刻例要认它），留；字空或同字的是重入记账，删
                if tuple(r) not in _before and (not r[0] or r[0] == shape):
                    db.conn.execute("DELETE FROM evictions WHERE instance_id = ? AND at = ?", (_rid, r[2]))
            db.conn.commit()
        if ok:
            res.added += 1
            if prov == "auto":
                res.ai_auto += 1
            # v1 来源（四庫 vol01）的同一格在 idx = slot − 1 上，形状对得上才认（2026-09-25：
            # 四庫 177 格两份并存，其中 37 格 v1 标的字是错的）。机器那份撤掉，人裁的不动。
            # v1 重键后没对上现格的留在 `v1:<book>:p:c:idx`，重键前是裸的 `<book>:p:c:idx`；按来源认
            from .._cv import V1_TWIN_COV, v1_twin_ids
            for t in v1_twin_ids(db_id):
                if t.split(":", 1)[0] == "v2":
                    continue
                row = db.conn.execute(
                    "SELECT a.provenance FROM admissions a JOIN instances i USING(instance_id) "
                    "  JOIN sources s ON s.source_id = i.source_id "
                    " WHERE a.instance_id = ? AND s.pipeline_version = 'v1'", (t,)).fetchone()
                if row and not is_human_prov(row[0]):
                    from .._cv import _unpng
                    from .._cv import verify_pair_elastic
                    n = dict(db.conn.execute(
                        "SELECT instance_id, data FROM derived WHERE kind='norm' "
                        "AND instance_id IN (?,?)", (db_id, t)))
                    if len(n) == 2 and verify_pair_elastic(
                            _unpng(n[db_id]), _unpng(n[t])).f1 >= V1_TWIN_COV:
                        from .._cv import evict_instance
                        evict_instance(db, t)
                        res.updated += 1
        else:
            res.skipped += 1        # admit_instance 的幂等闸：已进过库
        _apply_approx(db, db_id, shape, e)
    return res


def _seg_flag_of(book: str, key: str, memo: dict) -> dict:
    """某格（现行格键）的切分旗；只读页产物，同一格只算一次。读不到页产物、装的 cv 太旧、键不规范：返回 {}。"""
    k = (book, key)
    if k not in memo:
        try:
            from .._cv import products_root
            from ..seg_flags import seg_flags
            memo[k] = seg_flags(Path(products_root()), book, [key]).get(key, {})
        except Exception:      # noqa: BLE001
            memo[k] = {}
    return memo[k]


def _box_gate_of(book: str, key: str, memo: dict, expect_u=None) -> dict | None:
    """刻例入库写入闸（GUJI-884，`cell_box_gate`）：这一格的字块图框与书文现行格框核一次。读不到书文／产物／关了开关＝None（不核，不拦）。"""
    from ..cell_box_gate import check_cell, gate_on, pack_box
    if not gate_on():
        return None
    try:
        from .._cv import products_root
        from ..cell_at import Vol
        from ..review.seg_defect import book_id_of
        _v, pg, col, slot = key.split(":")
        sub = slot[-1] if slot and slot[-1] in "ab" else ""
        vk = ("vol", book)
        if vk not in memo:
            from .._cv import workspace_root
            memo[vk] = Vol(book_id_of(workspace_root()), book)
            memo[vk].products = Path(products_root()) / book
        box = pack_box(Path(products_root()) / book, int(pg), int(col), int(slot.rstrip("ab")), sub)
        g = check_cell(memo[vk], f"{pg}:{col}:{slot}", box, expect_u)
        return None if g["结论"] == "未核" else {**g, "pack_box": box}
    except Exception:      # noqa: BLE001
        return None


def _rebind_by_box(book: str, e, bg: dict, memo: dict, shape: str) -> tuple[str, int] | None:
    """人裁框对不上（GM2 12-24）：按字块图的框在同页找书文里唯一对得上的格（`find_cell_by_box`）；
    用户点的字等于那一格的书文现字才改绑，返回（新键「册:页:列:格」，u）；找不到、不唯一或字不同＝None（待改绑）。"""
    from ..cell_box_gate import find_cell_by_box
    try:
        v, box = memo.get(("vol", book)), bg.get("pack_box")
        if v is None or not box:
            return None
        pg = int(e.target.key.split(":")[1])
        addr = find_cell_by_box(v, pg, box)
        if addr is None or addr not in v.by_addr:
            return None
        u, ch = v.by_addr[addr]
        if ch != shape:
            return None
        return f"{e.target.key.split(':')[0]}:{addr}", u
    except Exception:      # noqa: BLE001
        return None


def _ai_variant_pool_on() -> bool:
    return os.environ.get("GUJI_AI_VARIANT_POOL", "1") != "0"


def _page_col_idx(e) -> dict:
    """入库行的页／列／位：优先事件 target；会员票等只带格键（target 没有 page／col／slot）的从格键 `book:page:col:slot` 取，
    不再写出空页、col 0、idx 0 的残行（GM4 12-23，脉经 2:18:2:9a 等 5 条）。slot 的 a／b、叠格 .n 去掉。"""
    t = e.target
    page, col, slot = t.page, t.col, t.slot
    if not (page and col and slot):
        parts = str(t.key or "").split(":")
        if len(parts) >= 4 and (parts[0] != "v2" or len(parts) >= 5):
            kp = parts[-3:]
            m = re.match(r"-?\d+", kp[2])
            page = page or kp[0]
            col = col or (int(kp[1]) if kp[1].lstrip("-").isdigit() else 0)
            slot = slot or (int(m.group(0)) if m else 0)
    return {"page": str(page or ""), "col": int(col or 0), "idx": int(slot or 0)}


def _is_human_truth(e) -> bool:
    from .levels import is_human_truth
    return is_human_truth(e)


def _apply_approx(db, db_id: str, shape: str, e: Event) -> None:
    """近似字侧表（overview#276）：`payload.approx` → `approx_labels` 一行（`ids`/`note` 可空）。

    - 带 `approx: true`：记（覆盖）。时间用事件的 `ts`，同一条事件重放写出同一行；
    - 不带 `approx`、这一格库里**有**近似标记、且是人裁：人改口了，撤标记并记 `approx_clears`；
    - 库里本来没有近似标记的格，不带 `approx` 的事件什么都不做——**老事件行为不变**。

    `no_glyph_lib` 的格不进库，也就没有实例可挂，这里够不着；文本侧表直接读事件（`approx_sidecar`）。
    幂等闸挡掉的重复确认（已在库、同字）照样走这里：人先确认、后来回头勾「近似」，要记得上。
    """
    p = e.payload or {}
    if p.get("approx"):
        db.set_approx(db_id, shape, ids=(p.get("ids") or "").strip() or None,
                      note=(p.get("note") or "").strip() or None,
                      reviewer=e.reviewer, at=e.ts)
    elif _is_human_truth(e):
        db.clear_approx(db_id, at=e.ts)


#: 本机没有这页的现行切分产物、算不出绑定（与「查到了、但没有这条事件的行」不同）。
NO_BINDINGS = None


def no_products_ok() -> bool:
    """命令行 `--waive admit_no_products_ok=<理由> --ticket <号>` 才允许无产物时按原键取图（明知缓存与裁决同版时用）。"""
    from .. import waive as _waive
    return _waive.on("admit_no_products_ok")


def _bindings_lookup(book: str, page: int) -> dict[str, dict] | None:
    """(book, page) → 该页裁决事件的绑定行 `{event_id: row}`；这页没有现行切分产物、或算不出 → `NO_BINDINGS`（None）。
    没有切分时绑定一律判 void／unanchored，那不是「裁决不该采信」，是本机没产物
    （`glyph-db rebuild` 补放人裁、只有字块缓存的机器）。

    ⚠️ 以前这里返回 `{}`，`_bound_key` 当「没有这条的绑定」按原键取图：字块缓存是现行切分的，
    事件键是裁决当时（更早切分）的，换过切分的页就贴错图（史記 11-26 回库 7,257 例，
    v2:03:94:5:2b 收成「應」图上是「故」）。现在无产物就是无产物：默认不取图、不进库，计 `res.no_products`。"""
    try:
        from .._cv import ProductStore
        from .._cv import _cells_versions, book_bindings
        store = ProductStore()
        v = _cells_versions(book, page, store)
        if not v or v[-1][0] != "current":
            return NO_BINDINGS
        return book_bindings(book, store=store, pages=[page])
    except Exception:
        return NO_BINDINGS


NO_PRODUCTS = "\0no_products"
NO_U_BIND = "\0no_u_bind"


def _bound_key(e: Event, book: str, bindings_of, memo: dict) -> str | None:
    """取图用的格键：绑定给出的现格号；绑定判不该采信 → None；没有这条的绑定 → 原键。"""
    from .._cv import bindings_usable as usable
    parts = (e.target.key or "").split(":")
    if len(parts) != 4 or parts[0] == "v2" or not parts[1].isdigit():
        return e.target.key
    bk, page = book or parts[0], int(parts[1])
    if (bk, page) not in memo:
        memo[(bk, page)] = bindings_of(bk, page)
    binds = memo[(bk, page)]
    if binds is NO_BINDINGS:
        return e.target.key if no_products_ok() else NO_PRODUCTS
    row = binds.get(e.id)
    if row is None:
        # 按 u 取图（GM2 12-23，CV0 定）：事件带 u，就必须在身份账／绑定里找到现行格；找不到不能退回按格号取，
        # 格号是判字当时的、页后来换过切分（含备选切法）就会取到同号别格（脉经 v2:1:14:9:17a 标冷、图是惡）。
        # 没有 u 的旧事件才照旧按格号（再由备选切法闸核）。GUJI_GLYPH_U_STRICT=0 关。
        a = e.target.anchor
        if _waive.refuse_off("GUJI_GLYPH_U_STRICT") and isinstance(a, dict) and a.get("u"):
            # 没有绑定行但 u 在本页现行身份账里（决定表直写的人裁没走绑定，如 sanshi-gold-1222 的母、𫝊，GM2 12-23）：
            # 按账里 u 现指的格取图，不丢
            cell = _ledger_cell_of_u(bk, page, a.get("u"), memo)
            return cell if cell else NO_U_BIND
        return e.target.key
    got = usable(row)
    if got is None and isinstance(row, dict) and row.get("status") == "review":
        # 绑定因框重叠（IoU）不够判「待审」，但事件的 u 在现行身份账里正指着绑定给的那个格：u 是身份，框只是辅助。
        # 例：sanshi-gold-1222 详情点选的框 x 方向是镜像的（y 对得上），母、𫝊 两条 IoU 0.43／0.57 被丢（GM2 12-23）。
        a = e.target.anchor
        if isinstance(a, dict) and a.get("u") and row.get("bound") \
                and _ledger_cell_of_u(bk, page, a.get("u"), memo) == row.get("bound"):
            return row.get("bound")
        # 事件没写 u（anchor.u 空）：绑定给的格就是事件键、该键在现行账里有 u、事件晚于该页账的最后一版（判字时就是这版切分）→ 同样采信
        if isinstance(a, dict) and not a.get("u") and row.get("bound") and row.get("bound") == row.get("key"):
            m, ts = _ledger_page(bk, page, memo)
            if row["bound"] in m and str(e.ts or "") >= ts:
                return row["bound"]
    if got is None and isinstance(row, dict) and row.get("status") == "unanchored" and not row.get("bound"):
        # 点选没带框（review_pages 补收等），绑定无从比框、判「未锚定」；但事件有 u，且 u 在现行账里正是事件键那一格：
        # u 是身份，键、u、账三者一致就采信（康熙 03:68:4:16a「歲」，GM2 12-23）。u 对不上或没有 u 的仍不采信。
        a = e.target.anchor
        if isinstance(a, dict) and a.get("u") and row.get("key") \
                and _ledger_cell_of_u(bk, page, a.get("u"), memo) == row.get("key"):
            return row.get("key")
    return got


def _ledger_page(book: str, page: int, memo: dict) -> tuple[dict, str]:
    """本页现行身份账（feedback/uid/<册>.jsonl 里该页最后一条）的 (map: 格键→u, 该条时间)；读不到就 ({}, "")。"""
    key = ("_ledger_page", book, page)
    if key not in memo:
        last, ts = {}, ""
        try:
            from .._cv import feedback_root
            p = Path(feedback_root()) / "uid" / f"{book}.jsonl"
            if p.exists():
                for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                    try:
                        r = json.loads(ln)
                    except ValueError:
                        continue
                    if r.get("page") == page and isinstance(r.get("map"), dict):
                        last, ts = r["map"], str(r.get("ts") or "")
        except Exception:                                 # noqa: BLE001  读不到账就当没有
            last, ts = {}, ""
        memo[key] = (last, ts)
    return memo[key]


_RENDERERS: dict = {}


def _render_patch(book: str, rkey: str, cache):
    """缓存没有的字块现切（step4 的 char_patch 生产函数）；切不出返回 None。"""
    try:
        if book not in _RENDERERS:
            from .._cv import ProductStore
            from .._cv import patch_renderer
            _RENDERERS[book] = patch_renderer(book, ProductStore(), cache)
        r = _RENDERERS[book]
        return r(rkey) if r else None
    except Exception:                                    # noqa: BLE001
        return None


def _ledger_cell_of_u(book: str, page: int, u, memo: dict) -> str | None:
    """本页现行身份账里 u 现指的格键；没有就 None。"""
    try:
        u = int(u)
    except (TypeError, ValueError):
        return None
    m, _ts = _ledger_page(book, page, memo)
    for k, v in m.items():
        if v == u:
            return k
    return None


def _has_binding(e: Event, book: str, bindings_of, memo: dict) -> bool:
    """这条裁决在现行切分上有可用的绑定行（按 u／指纹对回了现行格）。"""
    parts = (e.target.key or "").split(":")
    if len(parts) != 4 or not parts[1].isdigit():
        return False
    binds = memo.get((book or parts[0], int(parts[1])))
    if not binds or binds is NO_BINDINGS:
        return False
    row = binds.get(e.id)
    if row is None:
        return False
    from .._cv import bindings_usable as usable
    return usable(row) is not None


def _is_occluded(e: Event, book: str, occluded_of, memo: dict) -> bool:
    """事件指的格是否在印章遮挡块里。键解析不了 / 查不到 → False（交给后面的键解析去报错）。"""
    parts = (e.target.key or "").split(":")
    if parts and parts[0] == "v2":
        parts = parts[1:]
    if len(parts) != 4 or not parts[1].isdigit() or not parts[2].isdigit():
        return False
    slot, sub = parts[3], ""
    if slot and slot[-1] in "ab":
        slot, sub = slot[:-1], slot[-1]
    if not slot.lstrip("-").isdigit():
        return False
    bk, page = book or parts[0], int(parts[1])
    if (bk, page) not in memo:
        memo[(bk, page)] = occluded_of(bk, page)
    return (int(parts[2]), int(slot), sub) in memo[(bk, page)]


def glyphdb_recrop(events, **kw) -> ConsumeResult:
    res = ConsumeResult("glyphdb_recrop", n_events=len(events), skipped=len(events))
    res.errors.append("glyphdb_recrop 尚未接入（P1 之后）：请照旧走 `seed-ingest` + build_recrop_shard.py")
    return res


#: 有字裁定能撤掉的排除理由（人眼实锤的「不是字」「原刻残」「图形」；gate／pipeline-suspect 等别的来源不在此列）。
_LIFTABLE_REASONS = ("figure", "damaged", "not_a_char", "not_text")


def _lift_exclusions(lifts, path, res: ConsumeResult, dry_run: bool, events) -> None:
    """后来的**有字裁定**撤掉同一格的排除行（CV0 12-02：排除行不能手删，要由 consume 撤）。

    触发（两种，且必须晚于该排除行的来源事件）：
    - 人裁有字（`confirm`，`payload.v=confirm` 有 `shape`，`event_level`=human）；
    只认人裁；AI 有字裁定一律不撤排除（用户 12-24 20:05 PST 取消「让 AI 压过人裁的名单」，GM4 转述，GM3 12-25 改；
    原先带 `payload.override_human=true` 的 AI 事件可以撤，现在不行。已经撤掉、挪进 retired 文件的行不受影响，不会变回被排除）。
    被撤的行不删，挪进同目录 `crop_exclusions_retired.jsonl`（`retired_by=consume:char_confirm`，记事件 id），
    那格回到正常流程。计入 `res.withdrawn`。"""
    import json
    import time

    from .._cv import event_level

    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    idx = {r.get("instance_id"): i for i, r in enumerate(rows)}
    ts_of = _EventTs(events)
    gone: dict[int, dict] = {}
    for e in lifts:                       # events 已按时间序（replay_key）
        i = idx.get(e.target.key)
        if i is None or i in gone:
            continue
        r = rows[i]
        if r.get("origin") != "human" or r.get("reason") not in _LIFTABLE_REASONS:
            continue
        lv = event_level(e)
        if lv != "human":
            continue
        src_ts = ts_of(r.get("source_event"))
        if src_ts:
            if (e.ts or "") <= src_ts:
                continue
        elif (e.ts or "")[:10] < str(r.get("date") or ""):
            continue
        gone[i] = {**r, "retired": time.strftime("%Y-%m-%d"), "retired_by": "consume:char_confirm",
                   "retired_event": e.id,
                   "retired_note": f"后来的有字裁定「{(e.payload or {}).get('shape')}」（{e.id}，{lv}）撤排除"}
    res.withdrawn += len(gone)
    if dry_run or not gone:
        return
    keep = [r for i, r in enumerate(rows) if i not in gone]
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in keep), encoding="utf-8")
    tmp.replace(path)
    with open(path.with_name("crop_exclusions_retired.jsonl"), "a", encoding="utf-8") as f:
        for r in gone.values():
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    from .._cv import load_exclusions
    load_exclusions.cache_clear()


def _is_real_char(shape) -> bool:
    """裁定的 shape 是单个汉字（含 CJK 扩展／兼容区、PUA 造字）才算有字；□〓▣○ 等占位符、标点不算。"""
    s = str(shape or "").strip()
    if len(s) != 1 or ord(s) < 0x2E80:
        return False
    return not (0x3000 <= ord(s) <= 0x303F and s != "\u3007")   # 〓 等 CJK 符号区不算字（〇 算）


_HELD_UNKNOWN = "未知："


def _held_by_stop(e) -> str | None:
    """停落名单／human_batch_hold 命中的事件：收单补 route 也不写排除名单（排除名单进了，将来重放换包就会把现字换成 □；全唐文 12-23 认不出 5 格，12-28）。
    命中返回原因；**认不出 ws（没有 .central.json）或名单读不出也不放行**：返回「未知：…」（调用方计 held_unknown、告警、跳过不写、不记已消费）。"""
    import json as _json
    import os as _os
    try:
        root = _os.environ.get("GUJI_WORKSPACE") or "."
        from ..datastore.gitmode import ws_id_of           # 中心库模式读 .central.json，git 模式书仓读 workspace.yaml 的 id
        ws = ws_id_of(root)
    except Exception as ex:  # noqa: BLE001
        return f"{_HELD_UNKNOWN}读不到工作区号（.central.json／workspace.yaml：{type(ex).__name__}），判不了停落名单"
    if not ws:
        return f"{_HELD_UNKNOWN}工作区号为空，判不了停落名单"
    try:
        from .. import land_stop
        from ..account_registry import batch_holds
        if getattr(e, "batch", None) in batch_holds("human_batch_hold", ws):
            return f"暂缓批 {e.batch}（human_batch_hold）"
        t = e.target
        a = getattr(t, "anchor", None) or {}
        u = a.get("u") if isinstance(a, dict) else getattr(a, "u", None)
        if u is not None and getattr(t, "book", None):
            from ..ai_hold import blocked_human
            _bh = blocked_human(ws, str(t.book), int(u))      # 不落人裁格.tsv：与停落名单-u／暂缓批作用一致，任一命中都不写名单（GM4 12-28，SJ 史記 38 册 u26833）
            if _bh:
                return f"不落人裁格.tsv：{_bh}"
            return land_stop.check_by_u(ws, t.book, int(u))
    except Exception as ex:  # noqa: BLE001
        return f"{_HELD_UNKNOWN}停落名单／暂缓批读不出（{type(ex).__name__}: {ex}）"
    return None


def _count_held(res, why: str) -> None:
    res.held_stop += 1
    if why.startswith(_HELD_UNKNOWN):
        res.held_unknown += 1
        if res.held_unknown == 1:
            import sys
            print(f"⚠ {res.consumer}：{why}；这批事件一律跳过不写、不记已消费", file=sys.stderr)
    return None


def crop_exclude(events, list_path: str = "", dry_run: bool = False,
                 **kw) -> ConsumeResult:
    """`not_a_char` / `damaged` / `figure` 事件 → 追加进 `config/crop_exclusions.jsonl`。
    `seg_defect` 自 2026-09-20 起**不进名单**（见下面那段注释：切坏与否交给 Step7 准入闸）。

    2026-09-05 补的缺口：此前人在卡片上点「有噪声」「字形不完整」「非字」，
    事件只落进 `char-segmentation/instances` 金标，**没有任何东西把它写进排除
    名单**——于是下一轮重跑，这一格照样出现在待审队列里，也没有闸拦着它将来
    进库。名单才是 `exclusions.py` 里那条「不进库也不出审查卡」的执行者。

    口径照 `exclusions.py` 模块头：**只追加不删除**（重扫之后按名单逐条复核），
    `origin="human"`（人眼实锤那一档，与 gate/pipeline-suspect 分开），
    `evidence` 记触发的判据（quality 与人顺手认出的字）。已在名单里的跳过。
    """
    import json

    from .._cv import default_path, load_exclusions

    res = ConsumeResult("crop_exclude", n_events=len(events))
    hits = []
    lifts = []          # 后来的有字裁定：撤掉同格的排除行（只对 figure／damaged／not_a_char 那几档人裁排除）
    for e, _d in events:
        p = e.payload or {}
        _why = _held_by_stop(e)
        if _why:                             # 停落名单／暂缓批命中（读不出也算）：不写排除名单，计数报出，不标已处理（GM4 12-28）
            _count_held(res, _why)
            res.retry_ids.append(e.id)       # 不记已消费，撤行后下一趟再做
            continue
        if is_ai_negative(e):           # AI 判「不对」不进排除名单（否则格直接消失、不再进待审；CV4 12-21）
            continue
        if e.kind == "confirm" and p.get("v") == "confirm" and p.get("shape"):
            # 「有字裁定」要真是字：□〓▣○ 等占位／符号不是字（SJ 12-09：04:10:2:19b 的「无法识别」排除被 □ 撤掉），不撤排除
            if _is_real_char(p.get("shape")):
                lifts.append(e)
            continue
        if e.kind == "not_a_char" or (e.kind == "confirm" and p.get("v") == "not_a_char"):
            hits.append((e, "not_text", "not_a_char"))
        elif e.kind == "confirm" and p.get("v") == "damaged":
            # 原图破损、字形不可辨（2026-09-19 用户定）。这块图**永远**不该进字形库，
            # 也不该再出审查卡——人已经看过并了结了，与 `skip`（待办）相反。
            # `guess`（最像的那个字）只进金标与文本层的括注，不进库：形都不全，
            # 拿它当范本会把破损形钉成那个字的刻例。
            hits.append((e, "damaged", "damaged"))
        elif e.kind == "confirm" and p.get("v") in ("figure", "unrec"):   # unrec＝无法识别字（12-06 拆出），对 cv 同图片格
            # 图片格（GUJI-740）：这格是图形、不是字。同 damaged 一样不进库、不再出卡，字位占住；
            # 文本层（`report/slots`）按理由 `figure` 出 □＋图，Step9 导出写 char `fig`、fig.json 与裁图。
            hits.append((e, "figure", "figure"))
        elif e.kind == "confirm" and p.get("v") == "seg_defect":
            # **seg_defect 不再进排除名单**（2026-09-20 用户定）。切坏/带残留的图块
            # 该不该进库，交给 Step7 准入闸判，名单只收「不是字」与「原刻残」。
            # 依据：bxgb 名单 131 条 seg_defect 全是真字（「舉手一揖」的 手），被 9.1
            # 当非字吃掉；复核后放出 127 条，准入闸自动放行 95 条**与整理本全一致**、
            # 挡下 32 条送人审——闸本来就分得开，名单在这里只是把真字藏起来。
            # 事件仍照常落 `char-segmentation/instances` 金标（quality 四分类给切分
            # 评测用），只是不再写这份名单。旧名单里的存量用
            # `scripts/apply_exclusion_recheck.py` 复核后撤。
            # （此前这里还挡 quality=="clean"——Step4 随机层把 clean 也当一档裁决，
            # 2026-09-11/12 曾把 clean 写进名单；现在整档不写，那条护栏一并失效。）
            continue
    res.skipped = len(events) - len(hits) - len(lifts)
    path = Path(list_path) if list_path else default_path()
    if lifts and path.exists():
        res.skipped += len(lifts)
        _lift_exclusions(lifts, path, res, dry_run, events)
    elif lifts:
        res.skipped += len(lifts)
    if not hits:
        return res
    known = set(load_exclusions(path))
    rows = []
    for e, quality, reason in hits:
        iid = e.target.key
        if iid in known:
            res.skipped += 1
            continue
        known.add(iid)
        ev = [quality]
        p = e.payload or {}
        if p.get("shape"):
            ev.append(f"shape={p['shape']}")
        note = f"审查卡片人裁：{quality}"
        if reason == "damaged":
            # `guess` 进名单（不只进金标）：seed_admit 读的是名单，文本层要据此
            # 渲成 `□（？塊）`。存成 `guess=塊` 这种形状而不是塞进 shape——
            # 名单的 evidence 是给人看的账，shape 那个键别的地方当「进库字形」用。
            if p.get("guess"):
                ev.append(f"guess={p['guess']}")
                note = f"审查卡片人裁：原图破损，最像「{p['guess']}」"
            else:
                note = "审查卡片人裁：原图破损，认不出"
        elif reason == "figure":
            # `alt`（图的说明）进名单：导出写 fig.json 时取它（`feedback/figures.figure_cells`）。
            from .levels import unk_of
            if unk_of(p):
                # 无法识别字（char v0.5 `unk`；事件 v=unrec 或旧写法 v=figure＋unk）：对 cv 同图片格，导出才区分；描述进名单 `unk=`
                ev.append(f"unk={unk_of(p)}")
                note = f"审查卡片人裁：无法识别字（{unk_of(p)}）"
            else:
                if p.get("alt"):
                    ev.append(f"alt={p['alt']}")
                note = "审查卡片人裁：图形，不是字" + (f"（{p['alt']}）" if p.get("alt") else "")
        rows.append({
            "date": (e.ts or "")[:10],
            "evidence": ev,
            "instance_id": iid,
            "note": note,
            "origin": "human",
            "reason": reason,
            "round": "r2",
            "source_event": e.id,
        })
    if dry_run:
        res.added = len(rows)
        return res
    if rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        load_exclusions.cache_clear()
    res.added = len(rows)
    return res


def _product_book(st, book: str, cache: dict) -> str:
    """事件里的册名 → 产物库里实际的册目录名（GM2 12-05，脉经 keep-human 批 key 写 `02`、产物目录是 `2`）。

    只归一**纯数字**册名的前导零：本机产物库里恰有一个纯数字目录与它数值相等（`02`↔`2`、`2`↔`002`）就用那个；
    原名目录已在、没有或不止一个（`2` 与 `02` 并存）都照原名，不猜。带字母的册名（`vol02`、`sjwy01`）一律不动，
    三位册号只与数值相等的目录配（`102` 不会配 `02`）。"""
    if book in cache:
        return cache[book]
    out = book
    root = getattr(st, "root", None)
    if book.isdigit() and root is not None and not (Path(root) / book).is_dir():
        try:
            hits = [d.name for d in Path(root).iterdir()
                    if d.is_dir() and d.name.isdigit() and int(d.name) == int(book)]
        except OSError:
            hits = []
        if len(hits) == 1:
            out = hits[0]
    cache[book] = out
    return out


def product_invalidate(events, product_store=None, dry_run: bool = False, frozen_vols=None, max_pages: int | None = None,
                       allow_many: bool = False, **kw) -> ConsumeResult:
    """人裁落定 → 该页的某步产物显式失效（`ManifestEntry.invalidated`），引擎据此
    标 stale、下次跑批重算，下游沿 DAG 跟着过期。

    路由 `extra.step` 指定失效哪一步（cutline → row_segment）。只标不跑。
    没跑过的页（manifest 里没条目）算 skipped，不是错。

    ⚠️ 新接到既有路由上时，历史事件对这个消费者全是 pending——首次会把所有裁过的
    页一起标失效（vol02 就是 160 页 Step3 及下游）。要不追溯就先把历史事件对
    `product_invalidate` 记账（`guji events route --dry-run` 先看数）。

    作用范围：只在**本机**产物库（ProductStore）该步 `_manifest.jsonl` 追加一条带 `invalidated` 的副本（整页），
    不删产物文件、不改中心库、不改已存的产物包（含标 main 的包）、不改 book-text 和人裁。之后 `guji rerun --stale`
    或 `guji pipeline` 跑这册时才重算这些页。结果 `details` 逐条列册、步、页、事件、u、本机有无产物
    （`has_product` 空＝这台机器没跑过这页，真跑会算 skipped）。
    """
    from .._cv import page_key
    from .._cv import ProductStore

    st = product_store or ProductStore()
    res = ConsumeResult("product_invalidate", n_events=len(events))
    done: dict[tuple[str, str, str], dict] = {}
    book_dirs: dict[str, str] = {}
    # 两道闸（GM4 12-22，史記 5,466 页事故预防）：这个消费者按设计不追溯，旧事件从没记过账，一次真跑会把整册旧裁定的页全标过期，
    # 之后谁跑 `guji rerun --stale`／pipeline 就是整册重跑；出过 v0.1 的册不许重跑。
    # A 闸：出过 v0.1 的册不标（事件照记账，只是不对这册的页下手）；B 闸：一次要标的页数超过上限就整次停下、不标不记账，
    # 报涉及哪些册、各多少页，确认后加 --waive invalidate_allow=<理由> --ticket <号> 或传 allow_many=True。
    frozen = _invalidate_frozen_vols() if frozen_vols is None else {_vol_norm(v) for v in frozen_vols}
    limit = INVALIDATE_MAX if max_pages is None else max_pages
    frozen_n: dict[str, int] = {}
    todo: list[tuple[dict, str, str, str]] = []        # 通过闸、等着真标的 (row, book, step, key页)
    for e, d in events:
        step = (d.extra or {}).get("step")
        t = e.target
        book, page = t.book, t.page
        if (book is None or page is None) and t.unit == "cell":
            # 从 key 反解（2026-09-21）：写入方**多半不填** `book`/`page`——bxgb 实测
            # 1,558 条 cell 事件里 822 条（53%）两个字段都是 None，而 `key` 一直是
            # 完整的 `<book>:<页>:<列>:<格>`。`decided_cells` 早就为同一件事按 key
            # 前缀兜底了，这里没兜，于是过半的人裁**不触发产物失效**：裁决进了库，
            # seed_admit 不知道，待审列表照旧端出那张卡（09-20 报的「裁完再载入还在」
            # 就是这条路由缺席，补上路由之后又被这半数空字段挡掉一半）。
            parts = (t.key or "").split(":")
            if len(parts) >= 3 and parts[1].isdigit():
                book = book or parts[0]
                page = page if page is not None else int(parts[1])
        if not step or book is None or page is None:
            res.skipped += 1
            res.errors.append(f"{e.id}: 路由没给 extra.step，或事件没 book/page 且 key {t.key!r} 反解不出")
            continue
        book = _product_book(st, str(book), book_dirs)   # 册名前导零归一到产物库实际目录（02↔2）
        if "*" in frozen or _vol_norm(book) in frozen:  # A 闸：出过 v0.1 的册不标，事件照记账
            frozen_n[book] = frozen_n.get(book, 0) + 1
            res.skipped += 1
            continue
        # 定字步 seed_admit／char_decide 两名并认：同时失效两名（没跑过的名不算错），一页只计一次
        key = (book, DECIDE_NEW if is_decide_step(step) else step, page_key(page))
        u = (e.payload or {}).get("u") if isinstance(e.payload, dict) else None
        if key in done:
            row = done[key]
            row["events"].append(e.id)
            if u is not None and u not in row["u"]:
                row["u"].append(u)
            continue
        # 逐条明细（GM2 12-05，MJ 问 dry-run 只给计数核不出作废什么）：页级失效，u 只是触发它的事件带的格号，供核对
        row = {"book": book, "step": key[1], "page": key[2], "events": [e.id],
               "u": [u] if u is not None else []}
        done[key] = row
        res.details.append(row)
        steps = DECIDE_STEPS if is_decide_step(step) else (step,)
        ents = {s: st.manifest(book, s).get(key[2]) for s in steps}
        row["has_product"] = [s for s, en in ents.items() if en is not None]          # 本机 manifest 有这页条目的步名
        row["already_invalidated"] = any(en is not None and en.invalidated and en.recheck is None
                                         for en in ents.values())
        todo.append((row, book, step, key[2], f"人裁 {e.kind} {e.id}"))
    if frozen_n:
        res.details.append({"frozen": True, "reason": "出过 v0.1 的册不标过期（A 闸）", "by_book": dict(frozen_n)})
    # B 闸：一次要标的页数超限 → 整次停下，不标也不记账（errors 非空，route_and_consume 不记账）
    from .. import waive as _waive
    allow = allow_many or _waive.on("invalidate_allow")
    if limit is not None and not allow and len(todo) > limit:
        per: dict[str, int] = {}
        for row, book, *_ in todo:
            per[book] = per.get(book, 0) + 1
        top = "、".join(f"{b}册 {n} 页" for b, n in sorted(per.items(), key=lambda t: -t[1])[:12])
        res.errors.append(f"product_invalidate 一次要标 {len(todo)} 页过期，超过上限 {limit}（涉及 {len(per)} 册：{top}"
                          f"{'…' if len(per) > 12 else ''}）；多半是旧事件首次对这个消费者记账。确认要标请加 --waive invalidate_allow=<理由> --ticket <号>。本次没标也没记账")
        return res
    for row, book, step, page, reason in todo:
        if dry_run:
            res.added += 1
            continue
        if is_decide_step(step):
            hit = invalidate_decide(st, book, page, reason)
        else:
            hit = bool(st.manifest(book, step).invalidate(page, reason))
        row["marked"] = bool(hit)
        if hit:
            res.added += 1
        else:
            res.skipped += 1
    return res


#: B 闸缺省上限（页）；环境变量 GUJI_INVALIDATE_MAX 可改
INVALIDATE_MAX = int(os.environ.get("GUJI_INVALIDATE_MAX", "200") or 200)


def _vol_norm(v) -> str:
    return str(v).strip().lstrip("0") or "0"


def _invalidate_frozen_vols() -> set[str]:
    """A 闸名单：本工作区里「出过 v0.1」的册（归一去前导零）。来源三处合并，读不到的忽略（B 闸兜底）：
    ①中心库 progress_volume：stage 为 rough／fine／released，或登记了 text_version；
    ②环境变量 GUJI_INVALIDATE_FREEZE（逗号分隔册号，ALL＝整个工作区都不标）；
    ③工作区 ``config/product_invalidate_freeze.txt``（一行一册号，# 起注释）。
    进度表 stage 不一定记着出过 v0.1（史記各册还是 pipeline），所以②③是手工补充。"""
    out: set[str] = set()
    envv = os.environ.get("GUJI_INVALIDATE_FREEZE", "").strip()
    if envv.upper() == "ALL":
        return {"*"}
    out |= {_vol_norm(x) for x in envv.split(",") if x.strip()}
    try:
        from .._cv import workspace_root
        root = Path(workspace_root())
        fz = root / "config" / "product_invalidate_freeze.txt"
        if fz.is_file():
            for ln in fz.read_text(encoding="utf-8").splitlines():
                ln = ln.split("#", 1)[0].strip()
                if ln:
                    out.add(_vol_norm(ln))
        ws = root.name
        y = root / "workspace.yaml"
        if y.is_file():
            for ln in y.read_text(encoding="utf-8").splitlines():
                if ln.startswith("id:"):
                    ws = ln.split(":", 1)[1].strip()
        from ..datastore.d1conn import connect
        db = connect("main")
        for vol, cvb, stage, tv in db.execute(
                "SELECT vol, cv_book, stage, text_version FROM progress_volume WHERE book_id = ? OR ws = ?", (ws, ws)).fetchall():
            if stage in ("rough", "fine", "released") or tv:
                out.add(_vol_norm(vol))
                if cvb:
                    out.add(_vol_norm(cvb))
    except Exception:  # noqa: BLE001
        pass
    return out


CONSUMERS = {
    "gold_add": gold_add,
    "glyphdb_admit": glyphdb_admit,
    "glyphdb_recrop": glyphdb_recrop,
    "crop_exclude": crop_exclude,
    "product_invalidate": product_invalidate,
}

# Step8 复核裁决的三个出口（见 feedback/collate_consumers.py 模块头）。
# 单独一个模块、在这里并进来：它们回答的是「我们和证人谁对」，
# 与上面那批「这是什么字」不是一类，但走同一套路由与记账。
from .collate_consumers import COLLATE_CONSUMERS  # noqa: E402
CONSUMERS.update(COLLATE_CONSUMERS)

# 字形库体检裁决（2026-09-25，字形库 03）：问的是「库里这个刻例定的字对不对」。
from .glyph_audit import GLYPH_AUDIT_CONSUMERS  # noqa: E402
CONSUMERS.update(GLYPH_AUDIT_CONSUMERS)


def route_and_consume(log: EventLog, batch: str | None = None,
                      table: RouteTable | None = None,
                      store: GoldStore | None = None,
                      dry_run: bool = False, event_ids: set[str] | None = None,
                      only: set[str] | None = None,
                      **consumer_kw) -> dict:
    """把未消费的事件按路由表分发给各消费者；成功的记账。

    `consumer_kw` 透传给消费者（如 `glyphdb_admit` 的 `db_path`）——测试要
    指向库副本，别动真库。

    `event_ids`：只看这几条事件（控制台「写完直接消费」只该消费刚写进来的那几条）。
    2026-09-26 实测：不限定时，每存一条切线都把整批 419 条 × 12 个消费者重新过一遍
    路由表（11.5 万次规则匹配）、再各读一遍 MB 级的记账文件，一次保存 1–2 秒。
    路由结果按事件缓存，每条只算一次（原来每个消费者各算一遍）。

    **整段持人裁写锁**（2026-09-26，H 人裁单写者任务书件 1）：`crop_exclude`／
    `glyph_audit` 都是「读已有名单/账本 → 追加新行」，与 `mark_consumed` 一样是
    读改写，并发跑会互相踩；`dry_run` 只读不写，锁开销可忽略，一起包上更简单
    （锁可重入，且各消费者本来就该在同一快照上跑，不然「读到的 pending 集合」
    与「记账」之间还是可能被插一脚）。"""
    from .._cv import feedback_write_lock
    with feedback_write_lock(log.root):
        table = table or RouteTable.load(log.root / "routes.yaml")
        results: list[ConsumeResult] = []
        # 按 replay_key（时间序）喂给消费者：gold_add 等同 id 后写覆盖，跨批次按批次名排会让旧裁决盖掉新裁决
        evs_all = sorted(log.read(batch) if batch else log.iter_all(), key=replay_key)
        if event_ids is not None:
            evs_all = [e for e in evs_all if e.id in event_ids]
        dests = {e.id: table.destinations(e) for e in evs_all}
        for consumer, fn in CONSUMERS.items():
            if only is not None and consumer not in only:   # `only`：只跑这几个消费者（cellvotes write --no-consume 只补排除名单）
                continue
            mine = [e for e in evs_all if any(d.consumer == consumer for d in dests[e.id])]
            if not mine:
                continue
            done = log.consumed_ids(consumer)
            pairs = [(e, d) for e in mine if e.id not in done for d in dests[e.id] if d.consumer == consumer]
            if not pairs:
                continue
            res = (fn(pairs, store=store, dry_run=dry_run) if consumer == "gold_add"
                   else fn(pairs, dry_run=dry_run, **consumer_kw))
            results.append(res)
            if not dry_run and not res.errors:
                # ⚠️ 一个事件命中同一消费者的多条路由（如 cutline+border 同时进
                # touching-cuts 与 side-rule，两条去向都是 gold_add）时，`pairs`
                # 里同一个事件会出现两次——`consumed/<consumer>.jsonl` 因此被
                # 写两行。`consumed_ids()` 用 set 收，不影响幂等判定，但账本本身
                # 失真（2026-09-10 金标对账道实测：`consumed/gold_add.jsonl` 里
                # `evt_vol02-cutline_000032`/`000042` 各记了两次，是「事件数 507
                # vs gold_add 记账 509」这 2 条差值的全部来源）。按事件 id 去重
                # 再记账，金标本身（各分片各写一条）不受影响。
                seen: dict[str, Event] = {}
                retry = set(res.retry_ids) | {i for i, _w in res.skip_ids}   # 本机没法处理的（如没切分产物）和没绑上没入库的不记账，下回再试
                if consumer == "glyphdb_admit" and res.errors:
                    # 消费者报了错的格（如「缓存里没有字块」）同样不记已消费：全唐文 79 格就是这样被记成已消费却没入库（GM2 12-23）
                    heads = {m.split(": ", 1)[0] for m in res.errors}
                    retry |= {e.id for e, _ in pairs if e.id in heads or e.target.key in heads}
                for e, _ in pairs:
                    if e.id not in retry:
                        seen.setdefault(e.id, e)
                log.mark_consumed(consumer, seen.values(), note=batch or "")
        return {"batch": batch, "dry_run": dry_run,
                "results": [r.to_dict() for r in results],
                "unrouted": [e.id for e in evs_all if not dests[e.id]]}
