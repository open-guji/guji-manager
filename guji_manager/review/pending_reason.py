"""待审原因 `PendingReason`：一格**为什么还在待审**（sheldon 2026-11-03 定）。完整规范（各处怎么写、各仓副本、迁移记录）
见 guji-manager `doc/参考/待审原因/规范-PendingReason.md`。

全项目唯一真源：本模块的 enum ＋ 同目录 `pending_reasons.yaml` 的配置。待审单、人裁事件、文意裁定、看图结论、
网站票、book-text 里一律写字段 `pending_reason`，值是本 enum 的英文名（如 `"group_abstain"`），不写中文、不写码。

- 配置里的 `code`（如 `Z01`）只是分类用的一个值：按大类排序、分组统计。码永不复用，改名走弃用。
- 每格只有一个主原因：按 `priority` 从小到大取第一个命中的。
- **不确定一律 `unknown`**（含历史数据回填、以后新增的数据），不留空：`parse()` 对空值、认不出的值都给 `UNKNOWN`。
- **这不是判定依据**。依据（证据）现在是 seed_admit 的疑问码 `why[]`，将来可能另立 enum，不并进这里。

别的仓（网站 TS、后台看板、guji-manager、book-text 校验器）用 `python -m guji_manager.review.pending_reason --json`
导出的副本，并各自加一条测试核对与本仓一致。
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from functools import lru_cache
from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).with_name("pending_reasons.yaml")
FIELD = "pending_reason"


class PendingReason(str, Enum):
    """值＝名字的英文小写，写进所有数据里的就是这个值。顺序同 `pending_reasons.yaml`。"""

    SEG_PAGE_UNALIGNED = "seg_page_unaligned"
    SEG_COL_UNALIGNED = "seg_col_unaligned"
    COL_WIDTH_OUT_OF_BAND = "col_width_out_of_band"
    SEG_DEFECT = "seg_defect"
    SYMBOL_CELL = "symbol_cell"          # L06 2026-12-08：圈号 ○ 等符号格（整理本这位空、库认成口囗□日四），框没切坏
    MANUAL_CELLS_REMAPPED = "manual_cells_remapped"   # S05 2026-11-26：钉子按列图几何换算位移 >3px（cv v0.9.6）
    OCCLUDED_WITH_REF = "occluded_with_ref"
    OCCLUDED_NO_REF = "occluded_no_ref"
    HOLD_SEAL_GUARD = "hold_seal_guard"  # D03 v2：decision_trace.reason == hold:seal_channel_guard
    HARD_PAIR = "hard_pair"
    GROUP_ABSTAIN = "group_abstain"
    GROUP_CONFLICT = "group_conflict"
    GROUP_DEMOTED = "group_demoted"
    GROUP_REF_DISSENT = "group_ref_dissent"
    GROUP_WEAK = "group_weak"            # Z05 2026-11-06 停用，旧数据照读
    GROUP_UNCONFIRMED = "group_unconfirmed"  # Z07 2026-11-07 新增：一个字，缺规定的第二路确认
    NEAR_FORM_GUARD = "near_form_guard"
    VARIANT_PAIR = "variant_pair"
    LIB_TIE_PAIR = "lib_tie_pair"        # V03 2026-12-23（CV4）：本书登记的「分不开字对」表命中，两形平局退待审（cv seed_admit admit_risks.tie_pair_pass；书层 char_decide.tie_pairs 缺省空＝不生效）
    VARIANT_FORM_OPEN = "variant_form_open"  # V02 写法待定；旧名 group_form_open（Z06，2026-11-07 改归异体类）
    LIB_MISSING = "lib_missing"
    LIB_SPARSE_DISSENT = "lib_sparse_dissent"
    LIB_SPARSE_AGREE = "lib_sparse_agree"
    LIB_UNRECOGNIZED = "lib_unrecognized"
    GARBLE_GATE = "garble_gate"
    HOLD_TALL_BOX = "hold_tall_box"      # L07 v2：decision_trace.reason == hold:tall_box
    HOLD_NO_SUPPORT = "hold_no_support"  # L08 v2：decision_trace.reason == hold:no_support
    GLYPH_PENDING = "glyph_pending"
    REF_LACUNA = "ref_lacuna"
    REF_HINT_OCR_AGREE = "ref_hint_ocr_agree"  # R06 v2：无正式参校但 align_ref.ref_hint == OCR >= 0.80
    REF_HINT_OCR_DIFF = "ref_hint_ocr_diff"    # R07 v2：无正式参校但 align_ref.ref_hint 有值且未达 R06
    NO_REF_HIGH_OCR = "no_ref_high_ocr"        # R08 v2：真无参校、无 ref_hint，但 OCR >= 0.95
    REF_GAP = "ref_gap"
    REF_SIMPLIFIED = "ref_simplified"    # R05 2026-12-17：放行字是参校本的现代简体字（强简体清单），库首位不是对应繁体，退回待审（seed_admit.ref_simplified_veto）
    TABLE_UNREVIEWED = "table_unreviewed"   # T01 2026-12-22：表格格（col≥100000）机器只识字、不放行，人审（预填字另走 table_pre）
    REF_NONE_SOLO = "ref_none_solo"      # R04 2026-12-10：本页／列没配参校本、机器字单证据（原落 lib_unrecognized 细分 no_ref）
    REF_OCR_DIFF = "ref_ocr_diff"        # P01 Step6 对位时识别字（字形库首位）就≠参校字（replace 段）；旧名 ref_replaced
    REF_FINAL_DIFF = "ref_final_diff"    # P02 文本对位没给标签、整理本字只来自坐标对位，机器字≠参校字；旧名 ref_mismatch
    RULING_CONFLICT = "ruling_conflict"
    AI_PIN_ALONE = "ai_pin_alone"   # X07 2026-12-22：夹注半格 AI 级钉无第二证据，退待审（CV4 写）
    EXCL_PAGE_CHANGED = "excl_page_changed"   # X08 2026-12-26：排除名单里人裁过的格，所在页原图换过（page_sha256 不符），退待审（CV0 v0.12.46 写疑问码）
    VISION_FLAGGED = "vision_flagged"
    MACHINE_CHANGED = "machine_changed"
    EVICT_RECHECK = "evict_recheck"      # X06 2026-12-11：撤库重审闸退回的格，原挂 seg_defect 名下，去向是库线复核
    STAGE_MISSING = "stage_missing"      # C01 2026-12-11：管线缺件（刻例数读不到等），先补件重跑
    RECHECK_BLANK_OPEN = "recheck_blank_open"  # X09 v2：书文现为 □ 且无活跃卡的补开复审单（含宋书误标 C01）
    RECHECK_AUDIT = "recheck_audit"            # X10 v2：未命中字级原因的其他 recheck=1 复审单（替代删除 X04 后落 unknown）
    READER_REPORT = "reader_report"      # X05 2026-12-10：读者改字意见开的条目（review/reader_items.py）
    ANCHOR_MISS = "anchor_miss"          # A01 2026-11-09 标 main 后收尾：该格挂的标点／专名按格级对照表挪不过去
    ADD_DEL = "add_del"                  # A02 同上：增删格处，标点／专名要重挂
    ANCHOR_DRIFT = "anchor_drift"        # A03 同上：锚点挪过去了但位置存疑（格式检查「其他标点」漂移告警）
    UNKNOWN = "unknown"

    def __str__(self) -> str:  # 写 json、拼字符串时就是英文名
        return self.value

    @property
    def spec(self) -> "ReasonSpec":
        return specs()[self]


class Category(str, Enum):
    SEGMENTATION = "segmentation"
    OCCLUSION = "occlusion"
    GROUP = "group"
    HARD_PAIR = "hard_pair"
    NEAR_FORM = "near_form"
    VARIANT = "variant"
    GLYPH_LIB = "glyph_lib"
    REFERENCE = "reference"
    MISMATCH = "mismatch"
    REVIEW = "review"
    ANCHOR = "anchor"
    STAGE = "stage"
    TABLE = "table"


class Route(str, Enum):
    """去向：human 一定人审／llm 大模型统一过一遍（只收 high）／algo 先改算法／deferred 留到标点、专名阶段。"""

    HUMAN = "human"
    LLM = "llm"
    ALGO = "algo"
    DEFERRED = "deferred"


class Reviewer(str, Enum):
    """最终谁看：human／llm_then_human（大模型先过，其余回人）／none（不出单，算法放行或留后）。"""

    HUMAN = "human"
    LLM_THEN_HUMAN = "llm_then_human"
    NONE = "none"


class Ui(str, Enum):
    """网页卡片形态。"""

    PICK = "pick"
    CHOOSE3 = "choose3"
    FREE = "free"
    PAGE = "page"
    CONFIRM = "confirm"


@dataclass(frozen=True)
class ReasonSpec:
    reason: PendingReason
    code: str
    category: Category
    route: Route
    owner: str
    reviewer: Reviewer
    priority: int
    label: str
    hint: str
    ui: Ui
    detect: str
    legacy: dict = field(default_factory=dict)
    next: str = ""       # 下一步：谁、怎么做（12-11 起每个原因必填，见 pending_reasons.yaml 头注）


def _load(path: Path = CONFIG_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def specs() -> dict[PendingReason, ReasonSpec]:
    """enum → 配置。yaml 与 enum 对不上（多、少、值不合法）直接报错，不静默。"""
    raw = _load()["reasons"]
    names = {r.value for r in PendingReason}
    if set(raw) != names:
        raise ValueError(f"pending_reasons.yaml 与 PendingReason 不一致：yaml 多 {sorted(set(raw) - names)}，"
                         f"缺 {sorted(names - set(raw))}")
    out = {}
    for name, v in raw.items():
        r = PendingReason(name)
        out[r] = ReasonSpec(
            reason=r, code=v["code"], category=Category(v["category"]), route=Route(v["route"]),
            owner=v["owner"], reviewer=Reviewer(v["reviewer"]), priority=int(v["priority"]),
            label=v["label"], hint=v["hint"], ui=Ui(v["ui"]), detect=v["detect"], legacy=v.get("legacy") or {}, next=v.get("next") or "")
    return out


@lru_cache(maxsize=1)
def renamed() -> dict[str, PendingReason]:
    """改过名的旧名 → 新 enum（yaml `renamed`）。旧数据里的旧名照样认。"""
    return {old: PendingReason(new) for old, new in (_load().get("renamed") or {}).items()}


def parse(value) -> PendingReason:
    """数据里读到的值 → enum。改过名的旧名换成新名；空、None、认不出的一律 `UNKNOWN`（不确定就写 unknown）。"""
    if isinstance(value, PendingReason):
        return value
    v = str(value).strip() if value else ""
    if v in renamed():
        return renamed()[v]
    try:
        return PendingReason(v) if v else PendingReason.UNKNOWN
    except ValueError:
        return PendingReason.UNKNOWN


def by_code(code: str) -> PendingReason:
    for r, s in specs().items():
        if s.code == code:
            return r
    return PendingReason.UNKNOWN


def legacy_candidates(*, cause: str | None = None, cls: str | None = None) -> list[PendingReason]:
    """旧字段（cv 成因码 `cause`、卡片类别 `cls`）可能对应的新原因，按 priority 排。迁移旧数据用：只有一个就是它，多个要再看别的事实，
    一个都没有就是 `unknown`。"""
    hits = []
    for r, s in specs().items():
        if (cause and cause in (s.legacy.get("cause") or [])) or (cls and cls in (s.legacy.get("cls") or [])):
            hits.append(r)
    return sorted(hits, key=lambda r: specs()[r].priority)


def export() -> dict:
    """给别的仓用的副本（`--json`）：分类、去向、每个原因的全部配置。"""
    d = _load()
    return {
        "version": d["version"],
        "field": FIELD,
        "categories": d["categories"],
        "renamed": d.get("renamed") or {},
        "routes": d["routes"],
        "reasons": {r.value: {k: (v.value if isinstance(v, Enum) else v) for k, v in asdict(s).items() if k != "reason"}
                    for r, s in specs().items()},
    }


if __name__ == "__main__":
    import sys
    if "--json" in sys.argv:
        print(json.dumps(export(), ensure_ascii=False, indent=1))
    else:
        for r, s in sorted(specs().items(), key=lambda kv: kv[1].code):
            print(f"{s.code}\t{r.value}\t{s.route.value}\t{s.owner}\t{s.label}")
