"""判一格的待审原因 `PendingReason`（A31，sheldon 2026-11-03 定）：出单时算好、写进待审单的 `pending_reason`。

取代 `review/causes.py` 的成因码（A1…I）与 `review/cards.py` 的卡片类别（`cls`）作为「为什么待审」的口径；
那两样过渡期照旧出（双写），两轮后停。判法搬自 A31 统计用的分类 v2（ai-team `按包统计人审率/classify_v2.py`），
按 `pending_reasons.yaml` 里的 `priority` 从小到大逐条试，第一条命中的就是这一格的原因；都不中＝`unknown`。

**这里只判原因，不放行、不改字、不碰任何 Step**：读 seed_admit／align_ref／glyph_match 三层产物和待审单上已有的字段，
不在任何 Step 的 `code_deps` 里，产物指纹不变。判定依据（证据）照旧是 `why[]`，不在这里。

缺事实时不猜：比如没给字形库样本数（`lib_n`），「刻例太少」这两条就判不了，落到后面的规则或 `unknown`。
"""
from __future__ import annotations
from ..products_io import DECIDE_NEW, DECIDE_OLD, DECIDE_STEPS
from ..products_io import decide_pages

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .cards import doubt_codes
from .pending_reason import PendingReason as R, specs
from ..table_cols import is_table_col

#: 极难形近：机器字、整理本字、库首选全落在这几个字里（sheldon 11-03：留到标点、专名阶段）
HARD_CHARS = frozenset("日曰己已巳")
#: 整理本字在字形库的刻例 ≤ 这个数算「刻例太少」
LIB_SPARSE = 2
#: 同页无对位（或弱证据）格 ≥ PAGE_MIN 算整页对不上；同列无对位 ≥ COL_MIN 算整列对不上
PAGE_MIN, COL_MIN = 10, 5
#: 弱证据格（有参校字、机器字不同）只在「本列大多对不上」时才算进整页对不上：本列有参校字的格里机器字＝参校字的比例
#: 低于这个数。真错位的列几乎全不一致；半色调／褪色页对位是对的、只是认不准，列一致率多在 0.6 以上，不归 S01（A22 11-05）
COL_AGREE_MAX = 0.5
#: 碎片格（R02 深挖 11-06，sheldon 定直接改归 S04）：格框边长（√宽×高）小于本页同类（正文／夹注分开）格中位数的这个比例，
#: 或短边／长边小于 FRAG_ASPECT，是切坏的碎片；只对**整理本这位没字**的格生效（有整理本字的格走别的原因）。
FRAG_REL, FRAG_ASPECT = 0.6, 0.35
#: 并格判据（T27，QTW 12-10 随机看图：宽高比>1.6 的格抽样约 85% 是夹注双字并一格）：cell_shrink 格框 宽/高 超过它归 seg_defect 细分 merged
WIDE_ASPECT = 1.6
#: 并格判据收紧（2026-12-11，CV2 标定 cell_wide_pair＋Agent 看 w24 061–072 读回：旧判据只看宽高比 >1.6，merged 9 格里 7 格是 一／入／八／寸 本来就扁的字）：
#: 宽高比在 (WIDE_ASPECT, WIDE_ASPECT_MAX] 内，且框高 ≥ WIDE_MIN_H × 本页同类（夹注／非夹注分开）格框高中位数；扁字「一」框高小，被滤掉。
WIDE_ASPECT_MAX = 3.0
WIDE_MIN_H = 0.7
#: 「机器字＝整理本字＝库首位且分够高」：这样的格就算被闸降级也是清楚字（全唐文 12-10 看图：seg_defect 残留 90/90 框对字对；
#: w24 061–072 bleed 9 格里 5 格是它）。并格嫌疑、seg_defect 疑问码（外来墨／撤库闸降级）遇到它不再归 seg_defect，往后落（多半 L04 clear＝放行候选）。
STRONG_AGREE_COV = 0.95
#: 「机器改判」复审格：待审单上 recheck=true 且说明以此开头（auto_cycle 出的复审清单）
MACHINE_CHANGED_NOTE = "机器改判"
#: 11-05 起（cv #1148）只有「机器推翻最新人裁」才进复审，说明里带这几个字；老单上「机器改判…，无人裁」的复审格不算 X03，归 recheck。
MACHINE_OVERRULE_MARK = "推翻人裁"

_GARBLE = {"ctx_garble_shape", "shadow_veto", "ctx_garble_rare"}
_VARIANT = {"ref_lib_variant", "variant_indirect", "replace_form", "channel_off", "variant_tie", "pair_clf_admit_conflict"}   # variant_tie：cv v0.12.16 异体平票退待审（CV4）；pair_clf_admit_conflict：异体分类器放行时整理本字／对位字／库首位是该对另一个字，留审（cv 988b3b65）


def _same_sem(a: str | None, b: str | None) -> bool:
    """两字相同或同语义（码位异体：宫/宮、彝/彞、淸/清）；变体表读不到时退回字面相等。"""
    if not a or not b:
        return False
    if a == b:
        return True
    try:
        from ..output.same_char import _variant_map
        vm = _variant_map()
        return vm.semantic(a) == vm.semantic(b)
    except Exception:
        return False



def ref_missing(ch: str | None) -> bool:
    """整理本这位是〓（私用码未定字）、□（Kanripo 阙字占位，2026-12-11 起算缺字：此前把 □ 当真参校字，全唐文约 140 格被误标 lib_missing／near_form_guard／ref_final_diff）、▣（以图代字，2026-11-16 起与〓分开，见 cv `utils/gap.py`）、缅甸文占位或私用码（没码位的生僻字）。私用码（U+E000–F8FF、15／16 平面）11-07 起也算（A24 R01 核实，
    sheldon 同意）：史記整理本直接带私用码，不是殿本那套缅文占位；原先它们落 P02／L01。"""
    from ..refgap import ref_missing as _rm       # 唯一入口（refgap.py，与 cv utils/gap.is_ref_missing 同口径）
    return _rm(ch)


#: 符号格（SJ 12-08）：整理本这位空，机器字落在口囗□日四，或库前三含圈号○（cv `symbol_ref_blank`）。框没切坏，不归 seg_defect。
SYMBOL_CELL_CHARS = "口囗□日四"
SYMBOL_CIRCLE = "○"


@dataclass
class Cell:
    """判原因要用的一格事实（都从产物或待审单来，缺就是 None／空）。"""
    id: str
    char: str | None = None
    ref: str | None = None
    ref_op: str | None = None
    cands: list = field(default_factory=list)          # 库候选 [[字, 分], …]
    doubts: list = field(default_factory=list)         # seed_admit doubts 原样
    evidence: dict = field(default_factory=dict)
    recheck: bool = False
    note: str = ""
    cls: str | None = None                             # 待审单上的旧卡片类别（老单的 seg_defect 只有这里有；11-04 起不出单）
    seg_kind: str | None = None                        # 切坏细分（单上同名字段；产物里在 evidence.seg_kind），见 SEG_KINDS
    ref_left: str = ""                                 # 整理本这位前 20 字／后 20 字（缺字格回查私用码；其余格给 ref_suspect）
    ref_right: str = ""
    pua_code: str | None = None                        # 整理本这位的私用码永久编号「来源:码位」（如 daizhige:U+E123、siku-qiefen-v2:U+F1001），没有就空；glyph_pending 凭它判
    src: str | None = None                             # 单上的来源标记；"seg_selfcheck"＝出单同字对照自检放上单的已放行格（B1③）
    page_kind: str | None = None                       # 非正文页型（border_detect_gate page_type≠body，或职名页分支 roster）；正文页是 None。非正文页不判 S01
    col_agree: float | None = None                     # 本列（含已放行格）有参校字的格里机器字＝参校字的比例；不知道是 None（照旧算弱证据）
    bleed: bool = False                                # cell_shrink 给这格打了 boundary_ink 旗（框线／邻字墨溢进格框，A22 11-08 L04 残片判据第 2 条）；没读到就是 False
    gap_fill: bool = False                             # 参校本这一位有字、只是没对进链（cv align_ref gap_hint：两侧实锚、格数＝参校字数，cell_ref_kind=gap），且本列没有夹注格／切分疑问信号：不是整页／整列没对上，不判 S01／S02，落 R02；字只作候选
    ref_by_design: bool = False                        # 本页本就没配参校本（align_ref note「未配置整理本／未配置证人」，如全唐文 001–003 故意不带）：没有对位字是设计，不是对位／切分出了事；不判 S01／S02／R02，落字形类
    table_cell: bool = False                           # 格在表格列（col≥100000，table_cols.is_table_col）：T01 表格格未审，排在所有原因之前
    wide: bool = False                                 # cell_shrink 格框 宽/高 > WIDE_ASPECT（并格嫌疑，T27）；没读到就是 False
    seg_verified: bool = False                         # 书仓 seg-verified 清单里的格：只扣 seg_defect（不影响未对位、退字复核）
    evict_verified: bool = False                       # 切分线已核无误清单（`<册>/seg-verified.txt`，行可为 页:列:行 或整列 页:列）里的格：evict_review 码、机器判的 seg_defect、整页/整列对不上（S01/S02，12-15 框已看图核对、真因是整理本对不上）不再算（T27；12-14 扩到整列与机器 seg_defect）
    stage_gap: str = ""                                # 本格所在页／列的管线缺件（C01 detail）：ref_corpus（整理本配了读不到）／alt_cols（备选切分列键对不上）；空＝无
    frag: bool = False                                 # 格框明显小于本页同类格（半截字、墨点、框角），见 `FRAG_REL`；没读到 cell_shrink 就是 False
    ref_hint: str | None = None                        # v2：align_ref.ref_hint（对位链外候选参校字，R06/R07）
    ocr_top: str | None = None                         # v2：glyph_ocr 首位字（R06/R07/R08、L01/L07 细分）
    ocr_prob: float | None = None                      # v2：glyph_ocr 首位概率
    recheck_origin: str = ""                           # v2：待审单 recheck_origin（X09/X10 细分）

    @property
    def dt_reason(self) -> str:
        dt = (self.evidence or {}).get("decision_trace")
        return str(dt.get("reason") or "") if isinstance(dt, dict) else ""

    @property
    def codes(self) -> set[str]:
        return set(doubt_codes(self.doubts))

    @property
    def lib_miss(self) -> bool:
        return "lib_miss" in self.codes or any(isinstance(d, str) and d.startswith("库里没有") for d in self.doubts)

    @property
    def top(self) -> str | None:
        return self.cands[0][0] if self.cands else None

    @property
    def group(self) -> dict | None:
        return (self.evidence or {}).get("group")

    @property
    def has_ref(self) -> bool:
        return bool(self.ref) and not ref_missing(self.ref)

    @property
    def strong_agree(self) -> bool:
        """机器字＝整理本字＝库首位，库首位分 ≥ STRONG_AGREE_COV。"""
        try:
            return (self.has_ref and bool(self.char) and _same_sem(self.char, self.ref) and _same_sem(self.top, self.ref)
                    and float(self.cands[0][1]) >= STRONG_AGREE_COV)
        except (TypeError, ValueError, IndexError):
            return False

    @property
    def top_clear(self) -> bool:
        """机器字＝库首位且分 ≥ STRONG_AGREE_COV（不看整理本）。并格嫌疑（宽高比）遇到它不成立：
        全唐文 12-15 回测 65 册 1,941,953 格，宽高比判据命中 13,859 格，其中 13,810 格库首位分≥0.95，
        看图都是旦／且／之／王／人／入 这类本来就扁的单字（真并格的字块认不出高分）。"""
        try:
            return bool(self.char) and self.char == self.top and float(self.cands[0][1]) >= STRONG_AGREE_COV
        except (TypeError, ValueError, IndexError):
            return False

    @property
    def seg_evidence(self) -> bool:
        """切坏的硬证据（并格嫌疑、碎片、夹注不均、人标/自检标）：有它的格不因机器＝参校而豁免 seg_defect。"""
        return (self.cls == "seg_defect" or self.src == SELFCHECK_SRC or JIAZHU_UNEVEN in self.codes
                or (self.wide and not self.strong_agree and not self.top_clear) or (self.frag and not self.ref))


@dataclass
class Context:
    """整册（或整单）层面的事实。"""
    seal_pages: set = field(default_factory=set)       # 有 hold:seal_channel_guard 格的页
    page_noref: Counter = field(default_factory=Counter)
    page_weak: Counter = field(default_factory=Counter)
    col_noref: Counter = field(default_factory=Counter)
    col_diff: dict = field(default_factory=dict)        # 列 → 本列「有参校字且机器字≠参校字」的行号集，给 P01 shift 型用
    lib_n: Callable[[str], int] | None = None            # 老口径刻例数（含借来的）；只在没给 lib_split 时兜底
    are_variants: Callable[[str, str], bool] | None = None
    same_writing: Callable[[str, str], bool] | None = None      # 同一个字的不同写法（cv 暂归一表 forms，比 are_variants 窄）；Z 类折叠解法给字用它，没给退回 are_variants
    edge_tier: Callable[[str, str], str | None] | None = None   # 异体边分型 T1／T2／T3；给了就只认 T1、T2 算异体（V01 收窄）
    lib_split: Callable[[str], tuple[int, int]] | None = None   # 字 → (本书刻例数, 借来刻例数)，给 lib_missing 细分
    lib_own: Callable[[str], int] | None = None         # 字 → 本书版本的刻例数（n_confirmed）；L01–L03 边界用它
    gap_chars: dict = field(default_factory=dict)               # 字 → 缺件 detail（group_prompt:<组>／group_model:<组>）：书层缺文意提示词／字组模型时，该组的字没法判（见 `stage_gap_chars`）；没给＝空
    ws: str | None = None                                       # 本批格所在书的 ws（护栏豁免按书开放，认不出＝全关）
    cells_by_id: dict = field(default_factory=dict)             # id → Cell；guard_ref_exempt 查邻格用（整理本错位排除）
    glyph_pending: frozenset[str] = frozenset()                 # 私用码表里登记为「已判定待收」的永久编号；没给＝一个都不算


def _page(cid: str) -> str:
    return ":".join(cid.split(":")[:-2])


def _row(cid: str) -> int:
    import re
    m = re.match(r"\d+", cid.split(":")[-1])
    return int(m.group()) if m else -1


#: P01 ref_ocr_diff 细分（GUJI-788 #41，ref-ocr-diff 根因报告分型）：只用格内与同列事实判的几型，写成 ``<型>:<参校字>><机器字>``。
#:   no_top    机器无首选（候选空）
#:   shift     同列相邻行也「机器≠参校」（邻格错位，连着不一致）
#:   codepoint 两字是异体／同字写法（码位、口径不同）
#:   near      手工形近表里的一对（一方看错）
#:   other     以上都不是（含参校拆字／造字 ref_frag，待 IDS 部件接入再分出）
REF_OCR_KINDS = ("no_top", "shift", "codepoint", "near", "other")


def ref_ocr_kind(c: "Cell", ctx: "Context | None") -> str:
    if not c.cands and not c.char:
        return "no_top"
    if ctx is not None:
        rows = ctx.col_diff.get(_col(c.id)) or set()
        r = _row(c.id)
        if r >= 0 and (r - 1 in rows or r + 1 in rows):
            return "shift"
        if c.has_ref and c.char and ctx.are_variants and ctx.are_variants(c.ref, c.char):
            return "codepoint"
    if c.has_ref and c.char and tuple(sorted((c.ref, c.char))) in _near_pairs():
        return "near"
    return "other"


def _col(cid: str) -> str:
    return ":".join(cid.split(":")[:-1])


def build_context(cells: list[Cell], lib_n=None, are_variants=None, lib_split=None, glyph_pending=(), edge_tier=None,
                  lib_own=None, same_writing=None, gap_chars=None, ws=None) -> Context:
    ctx = Context(ws=ws, lib_n=lib_n, are_variants=are_variants, lib_split=lib_split, glyph_pending=frozenset(glyph_pending),
                  edge_tier=edge_tier, lib_own=lib_own, same_writing=same_writing, gap_chars=dict(gap_chars or {}))
    ctx.cells_by_id = {c.id: c for c in cells}
    ctx.seal_pages = {_page(c.id) for c in cells if c.dt_reason == "hold:seal_channel_guard"}
    for c in cells:
        if c.has_ref and c.char != c.ref:
            ctx.col_diff.setdefault(_col(c.id), set()).add(_row(c.id))
        if not c.has_ref and not c.ref_by_design and not c.gap_fill and not (c.recheck and not c.char and not c.cands and not c.doubts) and not _ref_hint_ocr_agree(c) and not _no_ref_high_ocr(c):
            if c.ref is None or not ref_missing(c.ref):      # 〓 是整理本缺字（R01），不算「无对位」（S01 深挖 11-06，与列一支同口径）
                ctx.page_noref[_page(c.id)] += 1
                ctx.col_noref[_col(c.id)] += 1
        elif c.char != c.ref and not c.group and "occluded" not in c.codes \
                and (c.col_agree is None or c.col_agree < COL_AGREE_MAX):
            ctx.page_weak[_page(c.id)] += 1
    return ctx


#: 算异体的边分型（A24 V01 深挖 11-06）：T3（只有通假、形近、简繁来源）不是异体。
VARIANT_TIERS = frozenset({"T1", "T2"})


#: 字典里有异体边、实为形近或通用的不同字（ZM 11-21 殿本 variant_pair 里挑出；兩/雨 是 twedu 的边，玉/王 hydzd＋twedu，
#: 住/往 twedu 且 cv 自动语义表也并成一个字）。这些对不算 V 类异体，落回形近等后面的规则（AI 文意判可以管）。
#: cv `config/variants/never_group.json` 同时登记（dev，随下一底库生效）；这里另写一份，装旧 cv 的机器也照此分类。
NOT_VARIANT_PAIRS = frozenset(frozenset(p) for p in ("兩雨", "味未", "玉王", "傅傳", "箸著", "住往", "奕弈", "寥𡚶", "虯蚪"))


def _denied(c: Cell) -> bool:
    """整理本字与库首位／机器字是人定「不是异体」的对。"""
    if not c.ref:
        return False
    deny = NOT_VARIANT_PAIRS
    return any(x and x != c.ref and frozenset((c.ref, x)) in deny for x in (c.top, c.char))


def _variant_with_ref(c: Cell, ctx: Context) -> bool:
    """异体：带异体疑问码；或整理本字与**库首位或机器字**在异体表里有边（A24 V01 深挖 11-06 收窄：不再看前五里其它候选，
    那些多是陪衬字碰巧与整理本有边；给了 `ctx.edge_tier` 时只认 T1／T2，通假、简繁的 T3 不算）。只改分类，不放行。
    整理本字与库首位／机器字是「不是异体」的对（`NOT_VARIANT_PAIRS`）不算异体（ZM 11-21 兩/雨）。"""
    if _denied(c):
        return False
    if c.codes & _VARIANT:
        return True
    if not (ctx.are_variants and c.has_ref and c.top and c.top != c.ref):
        return False
    for x in {c.top, c.char}:
        if not x or x == c.ref or not ctx.are_variants(c.ref, x):
            continue
        if ctx.edge_tier is None or ctx.edge_tier(c.ref, x) in VARIANT_TIERS:
            return True
    return False


def lib_own_n(c: Cell, ctx: Context) -> int | None:
    """参校字在**本书**字形库里的刻例数（L01／L02／L03 边界唯一用的数）。

    优先 `ctx.lib_own`（`lib_own_counts`：本书版本 `glyphs.n_confirmed`，不含借来的版本）；没给就退回 `ctx.lib_n`
    （老口径，所有版本求和、含借来的）。不用 `lib_split`（exemplars 数）：11-06 实测史記、全唐文库里有大批
    exemplars 指向缺失的 instances，按它数会把「一」这类常用字数成 0 例。两个都没给、或这一格没有参校字 → None（不猜，L02／L03 都不中）。
    A23 L03 深挖（sheldon 11-06 同意调 L01–L03 边界）：史記库借了全唐文，按老口径借来的刻例也算，少刻例字被算成 >2。"""
    if not c.has_ref:
        return None
    if ctx.lib_own is not None:
        return ctx.lib_own(c.ref)
    if ctx.lib_n is not None:
        return ctx.lib_n(c.ref)
    return None


def _sparse(c: Cell, ctx: Context) -> bool:
    """刻例太少：参校字本书库里 0～`LIB_SPARSE` 例。0 例的在 `classify` 里改归 L01（第一次进库）。"""
    n = lib_own_n(c, ctx)
    return n is not None and n <= LIB_SPARSE


#: 字组流程已定下字的决定（`evidence.group.decision`）；这样的格要是还在待审，不是字组的事。
GROUP_SETTLED = frozenset({"admit", "keep", "provisional"})


def _fold_fn(x: Context | None):
    """Z 类折叠「同字异形」用的判等：优先 ``same_writing``（cv 暂归一表，只认同一个字的写法），没给退回 ``are_variants``。
    cv 的异体表很宽（大／太、傳／傅、玉／王、戊／戌 都有边），拿它折会把文意与字形各执一字的真冲突折成一个字，落进 Z03
    （A24 Z03 深挖 11-07：全唐文 Z03 11 格里 9 格）。"""
    return (x.same_writing or x.are_variants) if x else None


def _distinct(sol: set, x: Context | None) -> list[str]:
    """解法给的字按同字异形折叠后的不同字；没给判等函数就逐字比。"""
    fold = _fold_fn(x)
    out: list[str] = []
    for ch in sorted(sol):
        if not any(ch == o or (fold and fold(o, ch)) for o in out):
            out.append(ch)
    return out


#: 字组流程的场景（`evidence.group.mode`），写进 Z 类的 `pending_reason_detail`：`<组>:<场景>`。
GROUP_SCENES = ("lift", "joint", "review")


def _group_kind(c: Cell, x: Context | None = None) -> R | None:
    """字组格 → Z 类原因（A24 Z 类梳理 11-07，sheldon 同意）。**只按解法给出了什么分**，场景（补放 lift／联合判 joint／
    复核 review）写进 detail，不再决定原因：

    - 字组已定字（admit／keep／provisional）、写法待定（form_open，归 V02）、整理本缺位（ref_missing／solo_weak）→ 不是 Z；
    - 唯一的反证是参校本〓（ref／coord_dissent 而参校字是〓）→ 不是 Z，落 R01 参校本缺字；
    - Z04 与参校本不同：给了一个字，参校本是另一个真字（补放 ref／coord_dissent，复核 group_flow_ref_dissent）；
    - Z02 判法打架：给了 ≥2 个不同字（同字异形折叠后）；
    - Z03 复核推翻：复核，一个字、与放行字不同；
    - Z07 差一路确认：一个字，但规定的第二路没确认（why=weak；联合判共字组弃权 why=joint）；
    - Z01 没把握：一个字都没给。
    真正的判序就是本函数的顺序；yaml 里 Z 类的 priority 只决定它们排在 H01 之后、N/V/L/R/P 之前。"""
    g = c.group
    if not g or "form_open" in c.codes:
        return None
    why, dec = g.get("why"), g.get("decision")
    if dec in GROUP_SETTLED:
        # 字组已经定了字，格还留在待审是后面的闸拦的（影子闸、人裁绑丢等），按后面的原因落（A24 Z05 深挖 11-06）。
        return None
    chars = _distinct({s.get("char") for s in g.get("solvers") or [] if s.get("char")}, x)
    if why in ("ref_dissent", "coord_dissent"):
        # 参校本这位是〓：不是「与参校本不同」，是参校本缺字（卿𨜊 组 235 格，A24 Z 类梳理 11-07）
        return None if ref_missing(c.ref) else R.GROUP_REF_DISSENT
    if why in ("ref_missing", "solo_weak"):
        return None
    if not chars:
        return R.GROUP_ABSTAIN
    if len(chars) >= 2:
        return R.GROUP_CONFLICT
    if dec == "demote":
        return R.GROUP_REF_DISSENT if "group_flow_ref_dissent" in c.codes else R.GROUP_DEMOTED
    if why in ("weak", "joint"):
        return R.GROUP_UNCONFIRMED
    # 其余（一个字，why=abstain／conflict 但几路只差写法等）：没有一路说了算，归没把握。
    return R.GROUP_ABSTAIN


#: 己已巳、日曰两个字组（cv groups 的组 id）。
HARD_GROUPS = frozenset({"jys", "ry"})


def _occluded(c: Cell) -> bool:
    return "occluded" in c.codes or bool(c.evidence.get("occluded"))


def _occluded_hard_ref(c: Cell) -> bool:
    """遮挡格、整理本字是己已巳日曰之一（A24 D01 深挖 11-08，第 7 轮 52 格里 19 格，看图 19/19 图上就是这一族的字）。
    印泥下库首位是噪声（唐、臯、包…），机器字是 None，所以 `_hard_pair` 的「三者全在组内」永远不中；但这一格就算没有印章也只能按文意定
    是组里哪一个，留在 D01 只会让人审白看一遍。按「为什么还停在这里」归 H01，和不遮挡的己已巳同一条路（折叠组／文意裁定）。只改分类，不放行。"""
    return _occluded(c) and c.has_ref and c.ref in HARD_CHARS and (not c.char or c.char in HARD_CHARS)


def _hard_pair(c: Cell, x: Context) -> bool:
    """极难形近：参校字／机器字／库首位全在己已巳日曰内，且①三者至少两个不同，或②（A24 Z01 深挖 11-06）三者同字但字组是 jys/ry、
    或库候选前两名都在己已巳日曰内——字形分不开，按 11-05 口径归 H01 按文意定，不再落 Z01。只改分类，不放行。"""
    if _occluded_hard_ref(c):
        return True
    s = {v for v in (c.ref, c.char, c.top) if v}
    if not s or not s <= HARD_CHARS:
        return False
    if len(s) >= 2:
        return True
    gid = (c.group or {}).get("id")
    top2 = [cd[0] for cd in c.cands[:2] if cd]
    return gid in HARD_GROUPS or (len(top2) == 2 and set(top2) <= HARD_CHARS)


def _near_pairs() -> frozenset[tuple[str, str]]:
    """cv 手工形近表（无序对，两端按码位排好）。读 cv 的形近字组登记表 `config/near_groups/v2.json` 里 `src` 含 hand 的对
    （cv `manager_api.near_registry_pairs`，W1 第二期 2026-11-28）；cv 还没有这个读口（旧版）就退回 `NEVER_MATCH_FAMILIES`，
    两者逐对相等（cv `tests/test_near_registry_readers.py`）。取不到 cv 就当空表（N01 只剩护栏一条）。"""
    global _NEAR_PAIRS
    if _NEAR_PAIRS is None:
        try:
            _NEAR_PAIRS = _hand_pairs_from_cv()
        except Exception:  # noqa: BLE001 —— 没装 cv 时不挡分类
            _NEAR_PAIRS = frozenset()
    return _NEAR_PAIRS


def _hand_pairs_from_cv() -> frozenset[tuple[str, str]]:
    from .. import _cv
    try:
        # 12-15 Sheldon：只要登记了的形近对（不限 hand）待审原因都归形近字
        pairs = _cv.near_registry_pairs("hand", "human", "shape", "near_groups", "font")
    except AttributeError:                 # cv 早于登记表第二期：没有 near_registry_pairs／registry_pairs
        pairs = _cv.NEVER_MATCH_FAMILIES
    return frozenset(tuple(sorted(p)) for p in pairs if len(p) == 2)


_NEAR_PAIRS: frozenset[tuple[str, str]] | None = None


#: 3a 降档格的库护栏值（evidence.guard）。open_set＝库外反证降档（cv #2415 起独立值，原先复用 never_match），
#: 归类照旧算形近护栏，免得开了 glyph_match.open_set 的书这批格掉到别的原因去。
LIB_GUARDS = ("conflict", "never_match", "open_set")


_IRON_OVER = frozenset({R.REF_LACUNA, R.LIB_MISSING, R.GARBLE_GATE, R.REF_GAP, R.NO_REF_HIGH_OCR, R.REF_SIMPLIFIED, R.VARIANT_PAIR})


def _iron_near(c: Cell) -> bool:
    """铁形近对降级：疑问码 iron_near_pair，或码缺失但 ``evidence.demoted_from.by == "iron_near_pair"``（cv v0.12.16）。
    不看参校本、不看 guard（39:5:9a 这类格 guard 为空、也没有参校字）。"""
    d = (c.evidence or {}).get("demoted_from")
    return "iron_near_pair" in c.codes or (isinstance(d, dict) and d.get("by") == "iron_near_pair")


#: 3a 库护栏豁免（CV4 12-25，CV0 令「放宽 3a 护栏」）：护栏只看字形库、不看整理本，大／太 这类整理本字高度一边倒的登记形近对，
#: 「整理本对齐字＝机器字＝库首位」时库护栏不再当形近存疑。范围＝cv 登记组里这几个**非同义形近组**；千干于子（zy）、己已巳（jys，
#: ref_free）、傳傅（fc，盲看 3 路读成傅）、异体组不在内。证据：guard 拦的 144 格两模型盲看（二选＋开放读）大太 76 格全对、人眼核零错。
#: **已开放字组名单，按书（ws）开**（CV0 12-25 定：只对三史开 dt rr wyu yr wm 五组；kou 不开；己已巳、千干、日曰、登记异体不开）。
#: 别的书要用，先按同一标准量（每组「由拦变放」格看过 ≥30 格零错，不足 30 全看零错）再加一行。缺省（ws 不在表里／认不出 ws）＝全关。
#: 回放／评测可用环境变量 `GUJI_GUARD_EXEMPT_GROUPS=dt,rr`（逗号分隔，对所有书）覆盖此表。
#: 后四组样本小（rr 8、wyu 6、yr 3、wm 1 格），累计看图表与关组办法见 ai-team domain/CV/CV4/3a护栏放宽-1225/分组累计表.md。
#: 12-25 08:34Z CV0 令：三史五组豁免临时全关。12-27 起「按书开哪些字组」由书性质＋规则表给（行为 guard.exempt_groups；停用规则 R-guard-exempt-sanshi 记着原写法与开回条件），
#: 这里不再写书 id。
#: 摘了本格刻例后，库首位分要不低于这个数才豁免；None＝不设（CV3 重放量数后定）。
GUARD_EXEMPT_POST_MIN: float | None = None


def _ws_of_products(products_dir) -> str | None:
    """`<工作区>/products` → ws（工作区目录名 `<ws>` 或 `<ws>-<书名>`）；认不出＝None。"""
    try:
        return Path(products_dir).resolve().parent.name.split("-")[0] or None
    except Exception:  # noqa: BLE001
        return None


def _ws_from_env() -> str | None:
    import os
    w = os.environ.get("GUJI_WORKSPACE")
    return Path(w).resolve().name.split("-")[0] if w else None


def guard_exempt_groups(ws: str | None = None) -> tuple:
    import os
    v = os.environ.get("GUJI_GUARD_EXEMPT_GROUPS")
    if v is not None:
        return tuple(g.strip() for g in v.split(",") if g.strip())
    ws = ws or _ws_from_env()
    if not ws:
        return ()
    try:
        from .. import book_policy
        return tuple(book_policy.behavior(ws).get("guard.exempt_groups") or ())
    except (OSError, ValueError):
        return ()


def _cell_neighbors(cid: str, by_id: dict) -> list:
    """同列同子格（a／b）前后各一格（slot±1）的 Cell，没有的跳过。id＝「册:页:列:格号[a|b]」。"""
    import re
    m = re.match(r"^(.*:)(\d+)([ab]?)$", cid or "")
    if not m:
        return []
    pre, slot, sub = m.group(1), int(m.group(2)), m.group(3)
    return [by_id[k] for k in (f"{pre}{slot + d}{sub}" for d in (1, -1)) if k in by_id]


def guard_ref_exempt(c: Cell, nbrs: list | None = None, ws: str | None = None) -> str | None:
    """库护栏（LIB_GUARDS）能不能豁免：返回豁免所依的组 id，不能返回 None。条件全满足才豁免：
    ①护栏值在 LIB_GUARDS；②整理本字存在、对位是 equal（不是 replace）、机器字＝整理本字＝库首位；
    ③库第二名（≠机器字；护栏由它而起）与机器字同属 `guard_exempt_groups(ws)`（该书已开放的字组，缺省空＝全关；ws 不给就取环境变量 GUJI_WORKSPACE）里的同一个组（登记的非同义形近对）。
    不含 coord_fallback／seal 等 lane 疑点（那些走自己的原因）：evidence.lane 非空的不豁免。
    ④整理本错位排除（CV0 12-25，GM3 汉书夹注○：整理本少了圈、把「宋」对到圈格上，机器首选因圆圈刻例也读「宋」，「整理本＝机器首选」一起错）：
    `nbrs`＝同列同子格前后各一格的 Cell（`_cell_neighbors`）。任一邻格整理本空着、而它的机器字＝本格机器字 → 不豁免。
    **不传 nbrs 就没有这道检查**，调用方要传（GM2 判法、N01 判法都传；对位修好前必须传）。
    注意：三者同字（整理本、机器首选、AI 字）不是三个独立证据，整理本错位时会一起错。"""
    opened = guard_exempt_groups(ws)
    if not opened:
        return None
    ev = c.evidence or {}
    if ev.get("guard") not in LIB_GUARDS or ev.get("lane") or c.stage_gap:       # stage_gap（备选列键对不上等）：库候选不一定是本格的，不豁免
        return None
    for n in (nbrs or ()):
        if n is not None and not n.has_ref and n.char and n.char == c.char:       # ④ 邻格整理本空、机器字与本格同字：疑整理本错位
            return None
    if not (c.has_ref and c.ref_op in ("equal", None) and c.char and c.char == c.ref and c.top == c.char):
        return None
    # ⑤ 首选靠本格自己的刻例的不豁免（CV0 12-25 08:35Z；cv #2935 起 glyph_match 同图摘自证）：
    #   证据里的 `img_self`（列表）缺＝没查（旧包），一律不豁免；**空列表 [] 也暂按未判、不豁免**：CV3 说 [] 只表示库里没有同图的本格刻例，
    #   不表示没有自证（重切／换图后旧刻例没 u、按图也可能认不出），等 CV3 的「可能有认不出的刻例」新标记出来再按标记判（12-25 08:50Z 协调者转）。
    #   所以眼下只有「摘掉了同图自证、摘后首位仍＝机器字」的格才可能豁免。「首位＝机器字」看的是摘后候选（c.top／c.cands），
    #   不再查「摘掉的刻例号在不在候选里」（恒真）。摘后首位分要 ≥ GUARD_EXEMPT_POST_MIN（None＝不设，等 CV3 回放量数再定）。
    img_self = ev.get("img_self")
    if not isinstance(img_self, list) or not img_self:
        return None
    if GUARD_EXEMPT_POST_MIN is not None:
        top_score = c.cands[0][1] if c.cands and c.cands[0] and len(c.cands[0]) > 1 else None
        if top_score is None or top_score < GUARD_EXEMPT_POST_MIN:
            return None
    comps = [c.cands[1][0]] if len(c.cands) > 1 and c.cands[1] and c.cands[1][0] != c.char else []   # 引起护栏的是库第二名（第三名以后分差更远，大太 的 天／犬／夭 就在这里）
    if not comps:
        return None
    try:
        from .._cv import groups_registry_mod
        GROUPS = groups_registry_mod.GROUPS
    except Exception:  # noqa: BLE001 —— 没装 cv 就不豁免
        return None
    for gid in opened:
        g = GROUPS.get(gid)
        if g is not None and c.char in g.members and all(o in g.members for o in comps):
            return gid
    return None


_NEAR_FORM_DOUBTS = frozenset({
    "near_agree_conflict",
    "pair_clf_opposite",
    "ctx_oppose",
    "pair_clf_oppose",
    "no_exemplar",
})


def _near_form(c: Cell, x: Context) -> bool:
    """形近护栏（A24 N01 深挖 11-06 收窄）：库护栏 conflict／never_match，或参校字与（机器字、库候选前三）里某字
    构成手工形近表里的一对。原先只要疑问码有 near_form（家族字碰巧排进候选前三）就算，约九成其实是库认不出，
    现在落到后面的 lib_sparse_dissent／ref_ocr_diff／ref_final_diff 等。只改分类，不放行。"""
    exempt = guard_ref_exempt(c, _cell_neighbors(c.id, x.cells_by_id), x.ws)       # 整理本＝机器字＝库首位的登记形近对：库护栏豁免（CV4 12-25；邻格整理本空且机器字同字的不豁免，CV0 12-25）；铁形近对／近字组冲突等闸照算
    if (c.evidence.get("guard") in LIB_GUARDS and not exempt) or _iron_near(c) or bool(c.codes & _NEAR_FORM_DOUBTS) or c.dt_reason == "hold:near_form_risk":      # 同 cv char_decide_reasons._near_form：iron_near_pair、near_agree_conflict、pair_clf_opposite、ctx_oppose（语料上下文模型强烈反对放行字、两字字形打平，Model 12-25）、pair_clf_oppose、no_exemplar、hold:near_form_risk
        return True
    if not c.has_ref or exempt:
        return False
    pairs = _near_pairs()
    others = {c.char, *(cd[0] for cd in c.cands[:3] if cd)}
    return any(o and o != c.ref and tuple(sorted((c.ref, o))) in pairs for o in others)


#: v2：OCR 高／中分门槛与空白补开标记
OCR_HIGH_MIN = 0.95
OCR_HINT_MIN = 0.80
BLANK_OPEN_NOTE_MARK = "书文现为 □、这格没有开着的卡"


def _ocr_tier(prob: float | None) -> str:
    if prob is None:
        return ""
    if prob >= OCR_HIGH_MIN:
        return "ocr_high"
    return "ocr_mid" if prob >= OCR_HINT_MIN else "ocr_low"


def _plane_kind(ch: str | None) -> str:
    if not ch:
        return ""
    return "ext_b" if ord(ch[0]) >= 0x20000 else "bmp"


def _ref_hint_ocr_agree(c: Cell) -> bool:
    return (
        not c.has_ref
        and bool(c.ref_hint)
        and not ref_missing(c.ref_hint)
        and bool(c.ocr_top)
        and c.ocr_prob is not None
        and c.ocr_prob >= OCR_HINT_MIN
        and c.ocr_top == c.ref_hint
    )


def _ref_hint_ocr_diff(c: Cell) -> bool:
    return (
        not c.has_ref
        and bool(c.ref_hint)
        and not ref_missing(c.ref_hint)
        and not _ref_hint_ocr_agree(c)
    )


def _no_ref_high_ocr(c: Cell) -> bool:
    return (
        not c.has_ref
        and not (c.ref_hint and not ref_missing(c.ref_hint))
        and not c.ref_by_design
        and bool(c.ocr_top)
        and c.ocr_prob is not None
        and c.ocr_prob >= OCR_HIGH_MIN
    )


def _is_recheck_blank_open(c: Cell) -> bool:
    return (
        c.recheck_origin == "first_blank"
        or c.src == "script:blank-open"
        or BLANK_OPEN_NOTE_MARK in c.note
    )


#: 每条原因的判法；按 yaml 的 priority 依次试。没有判法的原因（如 col_width_out_of_band 还没接）永远不中。
#: 钉子换算待核（cv row_segment 列旗，cards 出卡时挂到这一列每格的 doubts）
PIN_REMAPPED_DOUBT = "manual_cells_remapped"


def gap_of(c: Cell, x: Context) -> str:
    """这格的管线缺件（C01 detail）；没有就空串。优先级：格自带（整理本读不到、备选列键对不上）＞ 字组缺模型／提示词。
    字组缺件只算「字组本该管、但没跑」的格：有整理本字、机器字≠整理本字、没有字组证据（`evidence.group`），
    且整理本字与机器字（或库首位）同在缺件字集里（同一个组）。"""
    if c.stage_gap:
        return c.stage_gap
    if not x.gap_chars or not c.has_ref or c.group or c.char == c.ref:
        return ""
    g = x.gap_chars.get(c.ref)
    if g and any(x.gap_chars.get(o) == g for o in (c.char, c.top) if o and o != c.ref):
        return g
    return ""


def _machine_seg(c: Cell) -> bool:
    """机器判出的切坏（不含人裁来源的 cls／自检单）；切分线核过的格不算。"""
    return not c.evict_verified and not c.seg_verified and bool(
        (bool(c.codes & {"seg_defect"}) and not c.strong_agree) or JIAZHU_UNEVEN in c.codes
        or (c.wide and not c.strong_agree and not c.top_clear)
        or (c.frag and not c.ref and not is_symbol_cell(c)))


def _on_seal_page(c: Cell, x: Context) -> bool:
    return c.dt_reason == "hold:seal_channel_guard" or _page(c.id) in x.seal_pages


RULES: dict[R, Callable[[Cell, Context], bool]] = {
    R.STAGE_MISSING: lambda c, x: bool(gap_of(c, x)),
    R.EXCL_PAGE_CHANGED: lambda c, x: "excl_page_changed" in c.codes,
    R.RULING_CONFLICT: lambda c, x: "src_code_conflict" in c.codes,
    R.AI_PIN_ALONE: lambda c, x: "ai_pin_alone" in c.codes,
    R.VISION_FLAGGED: lambda c, x: "vision_flag" in c.codes,
    R.MACHINE_CHANGED: lambda c, x: c.recheck and c.note.startswith(MACHINE_CHANGED_NOTE) and MACHINE_OVERRULE_MARK in c.note,
    R.MANUAL_CELLS_REMAPPED: lambda c, x: PIN_REMAPPED_DOUBT in c.codes,
    # 切分线「已核」清单（seg-verified.txt）里的格：机器判出的切坏（codes 的 seg_defect、夹注不匀、宽扁、碎格）不再算；
    # 人裁来源（cls、自检单）不受影响（12-14 后汉书册08 AI 级旗列全看：看图切线在字缝上的列）。
    # 藏书章页（本批里有守卫扣下的格的页）：机器切分标记多是章印污点引出的，不算切分缺陷，改记留人审
    # （12-31 汉书候选包实测：出口闸拦的 1,223 格里约 1,150 格是这类；仍要人看过才放行，不会漏进正式版）。人裁来源不受影响。
    R.SEG_DEFECT: lambda c, x: c.cls == "seg_defect" or c.src == SELFCHECK_SRC
        or (_machine_seg(c) and not _on_seal_page(c, x)),
    # X06：撤库重审闸退回的格（原挂 seg_defect 名下，12-11 拆出）；有切坏硬证据的先归 S04（上一行优先级更小）
    R.TABLE_UNREVIEWED: lambda c, x: c.table_cell,
    R.EVICT_RECHECK: lambda c, x: EVICT_REVIEW in c.codes and not c.evict_verified,
    R.SYMBOL_CELL: lambda c, x: is_symbol_cell(c),
    R.OCCLUDED_WITH_REF: lambda c, x: _occluded(c) and c.has_ref and not _occluded_hard_ref(c),
    R.OCCLUDED_NO_REF: lambda c, x: _occluded(c) and not _occluded_hard_ref(c),
    R.HOLD_SEAL_GUARD: lambda c, x: c.dt_reason == "hold:seal_channel_guard" or (_machine_seg(c) and _on_seal_page(c, x)),
    R.SEG_PAGE_UNALIGNED: lambda c, x: c.page_kind is None and not c.ref_by_design and not c.gap_fill and not c.evict_verified and not (c.recheck and not c.char and not c.cands and not c.doubts) and not _ref_hint_ocr_agree(c) and not _no_ref_high_ocr(c) and (
        (not c.has_ref and not ref_missing(c.ref) and x.page_noref[_page(c.id)] >= PAGE_MIN)
        or (c.has_ref and c.char != c.ref and not c.group and (c.col_agree is None or c.col_agree < COL_AGREE_MAX)
            and x.page_weak[_page(c.id)] >= PAGE_MIN)),
    R.SEG_COL_UNALIGNED: lambda c, x: not c.ref and not c.ref_by_design and not c.gap_fill and not c.evict_verified and not (c.recheck and not c.char and not c.cands and not c.doubts) and not _ref_hint_ocr_agree(c) and not _no_ref_high_ocr(c) and x.col_noref[_col(c.id)] >= COL_MIN,
    R.HARD_PAIR: _hard_pair,
    R.GROUP_ABSTAIN: lambda c, x: _group_kind(c, x) is R.GROUP_ABSTAIN,
    R.GROUP_CONFLICT: lambda c, x: _group_kind(c, x) is R.GROUP_CONFLICT,
    R.GROUP_DEMOTED: lambda c, x: _group_kind(c, x) is R.GROUP_DEMOTED,
    R.GROUP_REF_DISSENT: lambda c, x: _group_kind(c, x) is R.GROUP_REF_DISSENT,
    R.GROUP_UNCONFIRMED: lambda c, x: _group_kind(c, x) is R.GROUP_UNCONFIRMED,
    R.GROUP_WEAK: lambda c, x: False,                       # Z05 11-06 停用
    R.LIB_TIE_PAIR: lambda c, x: "lib_tie_pair" in c.codes,             # V03 12-23（CV4）：书层 tie_pairs 分不开字对表命中；priority 48
    R.VARIANT_FORM_OPEN: lambda c, x: "form_open" in c.codes,
    R.GLYPH_PENDING: lambda c, x: bool(c.pua_code) and c.pua_code in x.glyph_pending,
    R.REF_LACUNA: lambda c, x: ref_missing(c.ref),
    R.LIB_MISSING: lambda c, x: c.lib_miss,
    # 要有整理本字才算 L05（A24 L05 深挖 11-06，sheldon 同意）：无对位的糊格（框线碎片、并格、圈点）不是「库首位错」，落到后面的 R02
    R.GARBLE_GATE: lambda c, x: bool(c.codes & _GARBLE) and c.has_ref,
    R.REF_HINT_OCR_AGREE: lambda c, x: _ref_hint_ocr_agree(c),
    R.REF_HINT_OCR_DIFF: lambda c, x: _ref_hint_ocr_diff(c),
    R.NO_REF_HIGH_OCR: lambda c, x: _no_ref_high_ocr(c),
    R.HOLD_TALL_BOX: lambda c, x: c.dt_reason == "hold:tall_box",
    R.REF_GAP: lambda c, x: not c.ref and not c.ref_by_design and not (c.recheck and not c.char and not c.cands and not c.doubts),
    R.REF_SIMPLIFIED: lambda c, x: "ref_simplified" in c.codes,           # R05 12-17：cv seed_admit.ref_simplified_veto 的疑问码；priority 58
    R.REF_NONE_SOLO: lambda c, x: c.ref_by_design and not c.has_ref and lib_unrecognized_kind(c, x) != "human_unbound",
    R.VARIANT_PAIR: _variant_with_ref,
    R.NEAR_FORM_GUARD: _near_form,
    R.LIB_SPARSE_AGREE: lambda c, x: False,                 # L03 11-07 停用，并入 L02（不论机器字是否＝参校字；A23，sheldon 11-07）
    R.LIB_SPARSE_DISSENT: lambda c, x: _sparse(c, x),
    R.REF_OCR_DIFF: lambda c, x: c.ref_op == "replace" or "replace_align" in c.codes,
    R.LIB_UNRECOGNIZED: lambda c, x: ((c.has_ref and c.char == c.ref) or (c.ref_by_design and not c.has_ref)) and c.dt_reason != "hold:context_vs_ref",
    R.REF_FINAL_DIFF: lambda c, x: (c.has_ref and c.char != c.ref) or c.dt_reason == "hold:context_vs_ref",
    R.HOLD_NO_SUPPORT: lambda c, x: c.dt_reason == "hold:no_support",
    R.RECHECK_BLANK_OPEN: lambda c, x: _is_recheck_blank_open(c),
    R.RECHECK_AUDIT: lambda c, x: c.recheck,
}


def is_symbol_cell(c: Cell) -> bool:
    if c.ref:
        return False
    return (c.char or "") in SYMBOL_CELL_CHARS and bool(c.char) or SYMBOL_CIRCLE in [cd[0] for cd in c.cands[:3] if cd] or c.dt_reason == "hold:symbol_review"


def _ordered() -> list[R]:
    return sorted((r for r in R if r is not R.UNKNOWN), key=lambda r: specs()[r].priority)


#: 切坏格细分（SJ 史記第 8 轮切坏检测，11-04 定）：作 seg_defect 的 pending_reason_detail，不新增取值。
#: merged 两字并一格；clipped 字被切掉一边或半截；bleed 邻格笔画溢入；frame_residue 框线残笔当成笔画。
#: jiazhu_uneven（史記雙行小注逐步切 cv#1011，11-04 A31 定）：夹注两行分法不是 ⌈N/2⌉／⌊N/2⌋、按整理本切的格，要人核；
#: 格上带 doubt 码 `jiazhu_uneven`（或 seg_kind=jiazhu_uneven）即归 seg_defect，细分记 jiazhu_uneven。
JIAZHU_UNEVEN = "jiazhu_uneven"
#: 出单同字对照自检（B1③，A20／A31 11-05 定）：单上 `src` 为它的格是自检从已放行格里挑出来改送人审的，
#: 原因归 seg_defect，pending_reason_detail 写 `SELFCHECK_DETAIL + seg_kind`（统计按这个前缀单独数）。
SELFCHECK_SRC = "seg_selfcheck"
SELFCHECK_DETAIL = "同字对照自检："
#: 撤库重审（Sheldon 11-09）：库内刻例审阅卡上人点了「撤库」的格（多半切坏、认不出字），cv seed_admit `evict_review` 闸
#: 退回待审、带 doubt 码 `evict_review`：归 seg_defect，细分记 evict_review。
EVICT_REVIEW = "evict_review"
#: 出口闸字框质量分拦截（cv `seed_admit.cut_quality_detail`，CV4 12-08，GM2/GM3 定方案 B）：仍归 seg_defect，细分写 `cut_quality:<头>`
#: （头＝foreign/trunc/merge/split），不新增原因取值；pending_stats 按这个前缀单独计数。
CUT_QUALITY_PREFIX = "cut_quality:"
SEG_KINDS = ("merged", "clipped", "bleed", "frame_residue", JIAZHU_UNEVEN, EVICT_REVIEW)


def seg_kind_of(c: Cell) -> str:
    """切坏细分：单上的 `seg_kind` 优先，其次产物 evidence.seg_kind，再次 doubt 码 jiazhu_uneven；不在 SEG_KINDS 里的不认。"""
    k = c.seg_kind or (c.evidence or {}).get("seg_kind")
    if k in SEG_KINDS or (isinstance(k, str) and k.startswith(CUT_QUALITY_PREFIX)):
        return k
    if JIAZHU_UNEVEN in c.codes:
        return JIAZHU_UNEVEN
    if EVICT_REVIEW in c.codes and not c.evict_verified and c.seg_evidence:
        return EVICT_REVIEW
    if c.wide and not c.top_clear:
        return "merged"
    if c.bleed:
        return "bleed"
    return "clipped" if c.frag and not c.ref else ""


#: 「少见的字」细分（A23，sheldon 11-04 定本书字样标注归书 Project）：作 lib_missing 的 pending_reason_detail，
#: 写成 ``<细分>:<整理本字>``，不新增取值。lib_missing 的意思是「库里没有像这一格的刻例」（glyph_match verdict=diff），
#: 不等于库里没有这个字；按整理本字在本书库、借来库里各有几例分开派单：
#:   ref_blank           整理本这一位没字（语料漏字／对位问题，不是字形库的事，转 CV4／书 Project）
#:   all_zero            本书、借来库都没有这个字（真缺字：首例人裁入库）
#:   own_zero_borrow_has 本书没有、借来库有（借来的字样不像这本：本书字样标注，归书 Project）
#:   own_has             本书已有这个字的刻例，这一格仍不像（多半淡印、切坏或形近：看图）
LIB_MISSING_KINDS = ("ref_blank", "all_zero", "own_zero_borrow_has", "own_has")


def lib_missing_kind(c: Cell, ctx: Context | None) -> str:
    """lib_missing 细分；没给库（``ctx.lib_split``）就不分（空串）。"""
    if not c.has_ref:
        return "ref_blank" if not c.ref else ""
    if ctx is None or ctx.lib_split is None:
        return ""
    own, borrowed = ctx.lib_split(c.ref)
    return "own_has" if own else ("own_zero_borrow_has" if borrowed else "all_zero")


#: 「库认不出」细分（A23，sheldon 11-06「理清 L04 流程」）：作 lib_unrecognized 的 pending_reason_detail，写成 ``<细分>:<整理本字>``，
#: 不新增取值。L04 是兜底：有参校字、机器字＝参校字、前面各条都没中。三书看图（ai-team 待审原因深挖/L04-库认不出.md）这样的格
#: 停下来的原因只有几种，对着 seed_admit 的 ``ref_lib_coord``（参校字＝库首位＝本格字就放）逐条看是哪一关没过，按先后取第一个：
#:   lib_diff       5a 判 diff（cov<0.85，带 lib_miss 码）、本书库已有这个字（≥3 例）：印糊整字，原来落 L01（A23 11-07 起归 L04／L05）
#:   lib_other      库首位不是参校字（多是糊墨，库认成笔画少的形近字，如 畫→書、全→今）：只能看图
#:   human_unbound  人裁绑丢、旧裁字与本格字不同（锚点漂移）：重锚或作废那条人裁事件
#:   doubt_blocked  带 ref_lib_coord 白名单以外的疑问码（如 coord_conflict）：看那个疑问
#:   low_cov        库首位＝参校字，但 cov < LIB_UNREC_COV（糊墨／印淡，殿本 ref_lib_coord 门槛）
#:   near_rival     库首位＝参校字，但另有别的字紧咬（差 < LIB_UNREC_GAP）
#:   clear          以上都没有：按 ref_lib_coord 该放，没放是因为这本书／这版单没开它（看单子出自哪版 cv、册 yaml 开没开）
#: 门槛与白名单取殿本 ``ref_lib_coord`` 的口径（cv seed_admit ``ref_lib_coord_cov/gap``、``_REF_LIB_COORD_DOUBTS``）；
#: 开了 ``reference_trust`` 的书（史記）门槛更松，这里的 low_cov／near_rival 对它偏严，只作分档，不作判定。
#:   no_ref         本页本就没配参校本（``ref_by_design``）：无参校字可比，库 unsure／上下文 margin 不够才停下来，看图
LIB_UNREC_KINDS = ("lib_diff", "lib_other", "human_unbound", "doubt_blocked", "low_cov", "near_rival", "clear", "no_ref")
LIB_UNREC_COV, LIB_UNREC_GAP = 0.96, 0.01
#: cv ``_REF_LIB_COORD_DOUBTS`` 里的码（中文说明「库 unsure」「上下文 margin 不足」等不是码，doubt_codes 本来就不取）。
#: ``context_page_end`` 由 cv #1184 后续 PR 加入（A31 11-06 裁定），这里先认。
REF_LIB_COORD_OK_CODES = frozenset({"ctx_guard_ref", "context_variant_form", "group_flow_abstain", "group_flow_joint",
                                    "group_flow_ref_dissent", "group_flow_coord_dissent", "human_unbound",
                                    "lane_coord_fallback", "near_form", "context_page_end"})


def lib_unrecognized_kind(c: Cell, ctx: Context | None = None) -> str:
    """lib_unrecognized 细分（见 ``LIB_UNREC_KINDS``）。给了 ``ctx.are_variants`` 时，紧咬的对手是参校字的异体不算（同 cv 按语义比）。"""
    if c.lib_miss:
        return "lib_diff"
    if c.ref_by_design and not c.has_ref:
        h = (c.evidence or {}).get("human_unbound") or {}
        return "human_unbound" if "human_unbound" in c.codes and h.get("char") and h.get("char") != c.char else "no_ref"
    if not c.cands or c.top != c.ref:
        return "lib_other"
    h = (c.evidence or {}).get("human_unbound") or {}
    if "human_unbound" in c.codes and h.get("char") and h.get("char") != c.char:
        return "human_unbound"
    if c.codes - REF_LIB_COORD_OK_CODES:
        return "doubt_blocked"
    top = float(c.cands[0][1])
    if top < LIB_UNREC_COV:
        return "low_cov"
    same = (ctx.are_variants if ctx is not None and ctx.are_variants else (lambda a, b: False))
    if any(x and x != c.ref and not same(c.ref, x) and top - float(v) < LIB_UNREC_GAP for x, v, *_ in c.cands[1:6]):
        return "near_rival"
    return "clear"


#: R02 ref_gap 细分（GUJI-788 #41）：`ref_unaligned`＝这一位周围的格大多也没对上整理本（对位断了，整理本这段其实有字，补位后重标）；
#: `ref_absent`＝周围都对上了、只缺这一位（整理本真无此字：脱字，人审）。用格自己的整理本前后文判（`seq` 里没对上的位置是 □），启发式，要抽样看图校准。
REF_GAP_KINDS = ("ref_unaligned", "ref_absent")
GAP_NEIGHBOR = 3           # 看前后各几位
GAP_UNALIGNED_MIN = 3      # 前后 2×GAP_NEIGHBOR 位里至少几位也没对上，算对位断了


def ref_gap_kind(c: "Cell") -> str:
    near = c.ref_left[-GAP_NEIGHBOR:] + c.ref_right[:GAP_NEIGHBOR]
    if not near:
        return ""
    return "ref_unaligned" if near.count("□") >= GAP_UNALIGNED_MIN else "ref_absent"


#: R01 ref_lacuna 细分（GUJI-788 #41）：整理本这位的占位符。`box` 是 □ 一类方框（Kanripo 阙字）；`dropped` 是〓／▣（整理本脱字、以图代字）；
#: `pua` 是私用码／缅文占位（没码位的字，待收字登记）。`zi_desc`（Kanripo `:zi` 录入者刻形描述）、`frag`（拆字碎片）要 cv 在对位层带出整理本原串，还没有，不判。
REF_LACUNA_KINDS = ("box", "dropped", "pua")


def ref_lacuna_kind(c: "Cell") -> str:
    from ..refgap import GAP_SYMBOLS, OTHER_BOX
    r = c.ref or ""
    if any(ch in OTHER_BOX or ch == "□" for ch in r):
        return "box"
    if any(ch in GAP_SYMBOLS for ch in r):
        return "dropped"
    return "pua" if r else ""


#: 成因判 R02 细分（12-16 全唐文 ref_gap 397 格实测：成因 A3/A4/A1 的对位类 299 格里 137 格被邻字启发式判成 ref_absent，真脱字 A9 只有 59 格）。
#: 成因码比邻字启发式准：A1 假空格、A3 列对位失败、A4 与现役对位冲突、A5 整页锚不上＝对位类；A9＝整理本这位真没字；其余成因（A6 等）不改。
REF_GAP_UNALIGNED_CAUSES = frozenset({"A1", "A3", "A4", "A5"})


def ref_gap_kind_by_cause(kind: str, cause: str | None) -> str:
    """R02 的 kind 按成因修正：对位类成因→ref_unaligned，A9→ref_absent，其余保持 `kind`。"""
    if cause in REF_GAP_UNALIGNED_CAUSES:
        return "ref_unaligned"
    if cause == "A9":
        return "ref_absent"
    return kind


def kind_of(reason: R, c: Cell, ctx: Context | None = None) -> str:
    """细分型，写 `pending_reason_kind`（不动 detail，卡片与 pending-stats 在读 detail；Agent 12-11）。
    v2：补充 R06(ocr_high/ocr_mid)、R07(diff/ocr_low/no_ocr)、R08(ext_b/bmp)、L01(ocr_high/ocr_mid/ocr_low)、L07(ext_b/bmp)、P02(ctx_vs_ref)、X09/X10(recheck_origin 或来源前缀)。"""
    if reason is R.REF_OCR_DIFF:
        return ref_ocr_kind(c, ctx)
    if reason is R.REF_GAP:
        return ref_gap_kind(c)
    if reason is R.REF_LACUNA:
        return ref_lacuna_kind(c)
    if reason is R.REF_HINT_OCR_AGREE:
        return "ocr_high" if (c.ocr_prob or 0) >= OCR_HIGH_MIN else "ocr_mid"
    if reason is R.REF_HINT_OCR_DIFF:
        if not c.ocr_top:
            return "no_ocr"
        if c.ocr_top == c.ref_hint:
            return "ocr_low"
        return "diff"
    if reason is R.NO_REF_HIGH_OCR:
        return _plane_kind(c.ocr_top)
    if reason is R.HOLD_TALL_BOX:
        return _plane_kind(c.ocr_top or c.char)
    if reason is R.LIB_MISSING:
        return _ocr_tier(c.ocr_prob)
    if reason is R.REF_FINAL_DIFF and c.dt_reason == "hold:context_vs_ref":
        return "ctx_vs_ref"
    if reason is R.RECHECK_BLANK_OPEN:
        return c.recheck_origin or (c.src if c.src else "first_blank")
    if reason is R.RECHECK_AUDIT:
        return c.recheck_origin or (str(c.src).split(":", 1)[0] if c.src else "recheck")
    return ""


def detail_of(reason: R, c: Cell, ctx: Context | None = None) -> str:
    """给人看的一点细节（字对、组 id、页号），不是判定依据。"""
    if reason is R.SEG_DEFECT:
        return SELFCHECK_DETAIL + seg_kind_of(c) if c.src == SELFCHECK_SRC else seg_kind_of(c)
    if reason is R.STAGE_MISSING:
        return (gap_of(c, ctx) if ctx is not None else c.stage_gap) or f"glyph_db:{c.ref or ''}"
    if reason is R.EVICT_RECHECK:
        return EVICT_REVIEW
    if reason is R.LIB_MISSING:
        k = lib_missing_kind(c, ctx)
        return f"{k}:{c.ref or ''}" if k else (c.ref or "")
    if reason is R.REF_HINT_OCR_AGREE:
        return f"{c.ref_hint or ''}:{c.ocr_prob:.2f}" if c.ocr_prob is not None else (c.ref_hint or "")
    if reason is R.REF_HINT_OCR_DIFF:
        return f"{c.ref_hint or ''}>{c.ocr_top or c.char or ''}"
    if reason is R.NO_REF_HIGH_OCR:
        return f"{c.ocr_top or ''}:{c.ocr_prob:.2f}" if c.ocr_prob is not None else (c.ocr_top or "")
    if reason is R.HOLD_TALL_BOX:
        return c.ocr_top or c.char or ""
    if reason is R.SYMBOL_CELL:
        return SYMBOL_CIRCLE if SYMBOL_CIRCLE in [cd[0] for cd in c.cands[:3] if cd] else (c.char or "")
    if reason in (R.SEG_PAGE_UNALIGNED,):
        return _page(c.id)
    if reason in (R.SEG_COL_UNALIGNED,):
        return _col(c.id)
    if reason.name.startswith("GROUP_") and c.group:
        mode = c.group.get("mode")
        return f"{c.group.get('id') or ''}:{mode}" if mode in GROUP_SCENES else str(c.group.get("id") or "")
    if reason in (R.HARD_PAIR, R.NEAR_FORM_GUARD, R.VARIANT_PAIR):
        return "/".join(sorted({v for v in (c.ref, c.char, c.top) if v}))
    if reason in (R.REF_OCR_DIFF, R.REF_FINAL_DIFF, R.LIB_SPARSE_DISSENT):
        return f"{c.ref or ''}>{c.char or ''}"
    if reason is R.GLYPH_PENDING:
        return c.pua_code or ""
    if reason is R.LIB_UNRECOGNIZED:
        return f"{lib_unrecognized_kind(c, ctx)}:{c.ref or ''}"
    if reason is R.REF_NONE_SOLO:
        return c.char or ""
    if reason is R.REF_SIMPLIFIED:
        ev = (c.evidence or {}).get("ref_simplified") or {}
        return f"{ev.get('char') or c.ref or c.char or ''}/{ev.get('lib_top') or c.top or ''}"
    if reason is R.LIB_TIE_PAIR:
        return str((c.evidence or {}).get("lib_tie_pair", {}).get("pair") or "".join(sorted({v for v in (c.char, c.top) if v})))
    if reason is R.LIB_SPARSE_AGREE:
        return c.ref or ""
    if reason is R.REF_LACUNA and c.ref and any(0xE000 <= ord(x) <= 0xF8FF or ord(x) >= 0xF0000 for x in c.ref):
        return "/".join(f"U+{ord(x):04X}" for x in c.ref)          # 私用码参校字写码位（同一码位跨书意思不同，不能拿别书码表定字）
    if reason is R.RULING_CONFLICT and "human_unbound" in c.codes:
        h = (c.evidence or {}).get("human_unbound") or {}
        return f"human_unbound:{h.get('char') or ''}>{c.char or ''}"
    if reason in (R.RECHECK_BLANK_OPEN, R.RECHECK_AUDIT):
        return str(c.src or "")
    return ""


def _first_entry(c: Cell, ctx: Context) -> bool:
    """参校字在本书库里一例都没有（`lib_own_n`＝0）：这一格是它第一次进库。"""
    return lib_own_n(c, ctx) == 0


def _equiv_in_lib(c: Cell, ctx: Context) -> str | None:
    """参校字本书 0 例时，找同字异码位：机器字、库候选前 6 里，与参校字是异体（`ctx.are_variants`）且本书刻例 ≥ LIB_SPARSE+1 的字。
    脉经 12-11：参校字 黄/属/歴/榖 本书 0 例，正字 黃 160／屬 143／歷／穀 133 刻例很多，是码位口径不是库缺字（GM2 定）。没有就 None。"""
    if not c.has_ref or ctx.are_variants is None or ctx.lib_own is None:
        return None
    try:
        from .._cv import variants_of
        known = [v for v, _src in variants_of(c.ref)]          # 异体表里参校字的所有同字异码位（不依赖这格候选里有没有）
    except Exception:  # noqa: BLE001 —— 旧 cv 没有就只看机器字和候选
        known = []
    for x in dict.fromkeys([c.char, *(cd[0] for cd in c.cands[:6] if cd), *known]):
        if (x and x != c.ref and ctx.are_variants(c.ref, x) and (ctx.lib_own(x) or 0) > LIB_SPARSE
                and (ctx.edge_tier is None or ctx.edge_tier(c.ref, x) in ("T1", "T2"))):          # 只认 T1／T2（同 V01 收窄），T3 是形近不是同字
            return x
    return None


def classify(c: Cell, ctx: Context) -> R:
    """一格 → 原因。按 priority 第一个命中的；都不中 `UNKNOWN`。

    字形库类 L01–L04 的边界（A23 L03 深挖 11-06、第 6 轮梳理 11-07，sheldon 同意）只看参校字在本书库里的刻例数 n（`lib_own_n`）：

        n = 0          → L01 lib_missing        第一次进库（不论机器字；借来的刻例不算）
        1 ≤ n ≤ 2      → L02 lib_sparse_dissent 刻例太少（不论机器字是否＝参校字；L03 11-07 起停用并入）
        n ≥ 3          → 带 lib_miss 码（5a 判 diff）的印糊整字：有乱码闸码落 L05，否则落 L04（细分 lib_diff）；
                         不带 lib_miss 码的照旧往后落（多半 L04 库认不出、P01／P02）

    带 `lib_miss` 码的格：整理本这一位没字（ref_blank）不是「库里没有它」，不归 L01，往后落（多半 R02）；
    没给字形库（n 是 None）时落 L04 lib_diff（12-10 起；原按老办法一律 L01，全唐文 99/100 格误标）。其余 L01–L04 的格不受影响。
    L04 里旧人裁锚点漂移（细分 human_unbound，数据问题不是库问题）改归 X01 裁定有冲突。"""
    for r in _ordered():
        rule = RULES.get(r)
        if not (rule and rule(c, ctx)):
            continue
        if r in _IRON_OVER and _iron_near(c):
            return R.NEAR_FORM_GUARD      # 铁形近对降级（cv v0.12.16）：根因是形近对，不归参校缺件／库缺字／异体等排在它前面的后落原因
        if r is R.LIB_SPARSE_DISSENT and _first_entry(c, ctx):
            if _equiv_in_lib(c, ctx):
                continue                                      # 同字异码位库里有刻例：不是第一次进库，往后落（V01／P01 codepoint）
            return R.LIB_MISSING
        if r is R.LIB_MISSING:
            if not c.has_ref:
                continue                                      # 整理本这位没字：不是库的事，往后落
            n = lib_own_n(c, ctx)
            if n == 0 and _equiv_in_lib(c, ctx):
                continue                                      # 同 L02 分支：参校字 0 例但同字异码位有刻例，不归 L01
            if n is None:
                # 刻例数读不到（没给库／库读错）：不知道库里有没有，不能说库缺字（QTW 12-10：100 格 lib_missing 99 格库里≥3 例），
                # 也不能说库认不出——是管线缺件，先补件重跑（12-11 起落 C01 stage_missing，detail glyph_db；原落 lib_unrecognized lib_diff）
                return R.STAGE_MISSING
            elif n >= 1:
                if n <= LIB_SPARSE:
                    return R.LIB_SPARSE_DISSENT
                if c.codes & _GARBLE:
                    return R.GARBLE_GATE
                if c.char != c.ref and (c.ref_op == "replace" or "replace_align" in c.codes):
                    return R.REF_OCR_DIFF                     # 读坏格（机器读成别的字，并非库不认）：根因是参校与机器分歧，归 P01 不归库（12-11）
                r = R.LIB_UNRECOGNIZED
        if r is R.LIB_UNRECOGNIZED and lib_unrecognized_kind(c, ctx) == "human_unbound":
            return R.RULING_CONFLICT
        if r is R.LIB_UNRECOGNIZED and c.bleed and lib_unrecognized_kind(c, ctx) == "lib_diff" and not _on_seal_page(c, ctx):
            return R.SEG_DEFECT                               # 印糊整字里带 boundary_ink 旗的是溢墨切坏，归切分 S04（A22 判据，A24 11-08）
        return r
    return R.UNKNOWN


# ── 读产物 ─────────────────────────────────────────────────────────────

def _load_layer(path: Path, key: str) -> dict | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if key in DECIDE_STEPS:            # 定字层：char_decide／seed_admit 两名并认
        return doc.get(DECIDE_NEW) or doc.get(DECIDE_OLD)
    return doc.get(key)


from ..alt_cut import align_for_seed, alt_cols_map  # noqa: E402,F401  搬到 alt_cut（12-10，免 import 环）；这里原名保留


def _page_kind(root: Path, name: str) -> str | None:
    """本页非正文页型：border_detect_gate 的 page_type 不是 body，或 row_segment 有列打了 roster（职名页分支）；正文页 None。"""
    bg = _load_layer(root / "border_detect_gate" / name, "border_detect_gate_manifest") or {}
    if bg.get("page_type") and bg["page_type"] != "body":
        return str(bg["page_type"])
    rs = _load_layer(root / "row_segment" / name, "cells") or {}
    if any("roster" in (c.get("flags") or []) for c in rs.get("columns") or []):
        return "roster"
    return None


#: align_ref 的 note：本册没配整理本／证人，或册里没写 references 读不到（cv align_ref `未配置整理本`／`未配置证人`／`整理本读不到`；QTW 11-08：全唐文 002 的 208 页都是「整理本读不到」）。
#: 另加册配置 `reference_profile` 声明 none 的页：cv align_ref 写 note「本页无参照（配置）」＋`ref_kind: "none"`（参校本属性 D 块，CV0 11-26）。
NOREF_NOTES = ("未配置整理本", "未配置证人", "整理本读不到", "本页无参照（配置）")


def _ref_by_design(root: Path, name: str) -> bool:
    """本页的对位层说「没配参校本」或「本页声明无参照」（不是锚不上、不是钉页无此页）→ 无对位是设计。
    机器认 `ref_kind == "none"`，备注只兜底老产物。"""
    ar = _load_layer(root / "align_ref" / name, "align_ref") or {}
    if ar.get("ref_kind") == "none":
        return True
    note = str(ar.get("note") or "")
    return any(n in note for n in NOREF_NOTES)


def _ref_unreadable(root: Path, name: str) -> bool:
    """本页对位层说「册配置了整理本却读不到」：cv align_ref ≥ 2026-12-12 写 `ref_unreadable: true`（与「设计上无参校」的 `ref_kind: none` 分开）。
    只认这个字段，不认备注文字——老产物只有「整理本读不到」备注，分不出是故意不配还是真读不到（全唐文 001–003），照旧按设计算（`_ref_by_design`），不落 C01。"""
    ar = _load_layer(root / "align_ref" / name, "align_ref") or {}
    return bool(ar.get("ref_unreadable")) and ar.get("ref_kind") != "none"


def _alt_gap_cols(seed: dict, raw_align: dict | None, align: dict | None) -> set[int]:
    """备选切分列键对不上：seed 的 `alt_cols` 里改用备选的列，换成备选对位后一个整理本字都没有，而主切法对位在这一列原本有字
    （备选草稿的格号与终稿格号对不上，待办 #12）。这些列的格不按看图放行，先修键。"""
    ids = alt_cols_map(seed.get("alt_cols") or (raw_align or {}).get("alt_cols"))
    if not ids or not raw_align or not align:
        return set()
    col_of = lambda cid: int(cid.split(":")[2])      # noqa: E731
    now = {col_of(c["id"]) for c in align.get("chars", []) if c.get("align_char")} | \
          {col_of(c["id"]) for c in align.get("coord") or [] if c.get("ref_char")}
    before = {col_of(c["id"]) for c in raw_align.get("chars", []) if c.get("align_char")} | \
             {col_of(c["id"]) for c in raw_align.get("coord") or [] if c.get("ref_char")}
    return {col for col in ids if col in before and col not in now}


def _none_cols(root: Path, name: str) -> frozenset[int]:
    """册配置 `reference_profile` 列级 none 段在本页声明的无参照列（cv align_ref 产物 `none_cols`，CV0 11-28）。"""
    ar = _load_layer(root / "align_ref" / name, "align_ref") or {}
    return frozenset(int(c) for c in ar.get("none_cols") or [])


def _bleed_ids(root: Path, name: str) -> set[str]:
    """本页 cell_shrink 打了 boundary_ink 旗的格 id。"""
    shr = _load_layer(root / "cell_shrink" / name, "char_index") or {}
    return {ch["id"] for key in ("columns", "alt_columns") for col in shr.get(key) or []
            for ch in col.get("chars") or [] if "boundary_ink" in (ch.get("flags") or [])}


def _frag_ids(root: Path, name: str) -> set[str]:
    """本页的碎片格 id：cell_shrink 的格框边长比本页同类格（夹注／非夹注分开）中位数小得多，或长宽比悬殊。"""
    shr = _load_layer(root / "cell_shrink" / name, "char_index") or {}
    boxes: dict[str, tuple[float, float, bool]] = {}
    for key in ("columns", "alt_columns"):
        for col in shr.get(key) or []:
            for ch in col.get("chars") or []:
                w, h = ch.get("width"), ch.get("height")
                if w and h and ch.get("id") not in boxes:
                    boxes[ch["id"]] = (float(w), float(h), ch.get("step3_kind") == "jiazhu")
    med: dict[bool, float] = {}
    for jz in (False, True):
        v = sorted((w * h) ** .5 for w, h, j in boxes.values() if j == jz)
        if len(v) >= 5:
            med[jz] = v[len(v) // 2]
    out = set()
    for cid, (w, h, jz) in boxes.items():
        if jz not in med:
            continue
        if (w * h) ** .5 < FRAG_REL * med[jz] or min(w, h) / max(w, h) < FRAG_ASPECT:
            out.add(cid)
    return out


def _wide_ids(root: Path, name: str) -> set[str]:
    """本页并格嫌疑格 id：cell_shrink 格框 宽/高在 (WIDE_ASPECT, WIDE_ASPECT_MAX] 且框高 ≥ WIDE_MIN_H×本页同类格框高中位数（T27，12-11 收紧）。"""
    shr = _load_layer(root / "cell_shrink" / name, "char_index") or {}
    boxes = [(ch["id"], float(ch["width"]), float(ch["height"]), ch.get("step3_kind") == "jiazhu")
             for key in ("columns", "alt_columns") for col in shr.get(key) or []
             for ch in col.get("chars") or [] if ch.get("width") and ch.get("height")]
    med: dict[bool, float] = {}
    for jz in (False, True):
        v = sorted(h for _, _, h, j in boxes if j == jz)
        if len(v) >= 5:
            med[jz] = v[len(v) // 2]
    return {cid for cid, w, h, jz in boxes
            if WIDE_ASPECT < w / h <= WIDE_ASPECT_MAX and (jz not in med or h >= WIDE_MIN_H * med[jz])}


def _verified_cells(root: Path) -> set[str]:
    """切分线核无误清单 `<产物根>/<册>/seg-verified.txt`：每行一个格号 `页:列:行`（同 book_cells 的键，不带册前缀）或整列 `页:列`，`#` 开头为注释。没有文件＝空集。"""
    p = root / "seg-verified.txt"
    if not p.is_file():
        return set()
    return {ln.split("#")[0].strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.split("#")[0].strip()}


def book_cells(products_dir, book: str, bigrams: Counter | None = None, verified: set[str] | None = None,
               seg_verified: set[str] | None = None) -> dict[str, Cell]:
    """全册没放行的格（排除名单除外；钉子换算待核列 `manual_cells_remapped` 的格放行了也算）→ `Cell`。格号不带册前缀（同 `causes.book_causes`）。

    给了 `bigrams` 就顺手把全册整理本字（按页、按列序连起来）的相邻二字计数加进去，给 `ref_suspect` 用。"""
    root = Path(products_dir) / book
    out: dict[str, Cell] = {}
    if verified is None:            # 产物根旧文件 `<册>/seg-verified.txt` 12-28 起停用（不扣、只在 launch prepare 提示改放书仓 seg-verified/）
        verified = set()
    seg_verified = seg_verified or set()      # 书仓 seg-verified 清单：只影响 seg_defect
    for f in sorted(decide_pages(root)):
        seed = _load_layer(f, "seed_admit")
        if not seed:
            continue
        raw_align = _load_layer(root / "align_ref" / f.name, "align_ref")
        align = align_for_seed(seed, raw_align) or {}
        alt_gap = _alt_gap_cols(seed, raw_align, align)
        unreadable = _ref_unreadable(root, f.name)
        gm = _load_layer(root / "glyph_match" / f.name, "glyph_match") or {}
        go = _load_layer(root / "glyph_ocr" / f.name, "glyph_ocr") or {}
        ocr_map: dict[str, tuple[str, float]] = {}
        for col in go.get("columns") or []:
            for ch in col.get("chars") or []:
                cs = ch.get("cands") or []
                if cs and cs[0] and len(cs[0]) >= 2:
                    ocr_map[ch["id"]] = (str(cs[0][0]), float(cs[0][1]))
        hints = align.get("ref_hint") or {}
        ref = {c["id"]: (c.get("align_char"), c.get("align_op")) for c in align.get("chars", [])}
        for c in align.get("coord") or []:
            if c.get("ref_char") and c["id"] not in ref:
                ref[c["id"]] = (c["ref_char"], "coord")
        from ..alt_cut import glyph_match_columns      # 备选切法列取 alt_columns 那份（CV3 12-22）
        cands = {c["id"]: c.get("candidates") or [] for col in glyph_match_columns(gm, root, int(f.name[1:5])) for c in col.get("chars", [])}
        kind = _page_kind(root, f.name)
        by_design = _ref_by_design(root, f.name)
        none_cols = _none_cols(root, f.name)
        frags = _frag_ids(root, f.name)
        wides = _wide_ids(root, f.name)
        bleeds = _bleed_ids(root, f.name)
        rs = _load_layer(root / "row_segment" / f.name, "cells") or {}
        remap_cols = {int(c["col"]) for c in rs.get("columns") or [] if PIN_REMAPPED_DOUBT in (c.get("flags") or [])}
        gap_ids = {k for k, v in (align.get("cell_ref_kind") or {}).items() if v == "gap"}
        seq = [(ch["id"], (ref.get(ch["id"], (None, None))[0] or "□")) for col in seed.get("columns", [])
               for ch in col.get("chars", []) if "excluded" not in (ch.get("doubts") or [])]
        at = {cid: i for i, (cid, _) in enumerate(seq)}
        if bigrams is not None:
            text = "".join(c for _, c in seq)
            bigrams.update(text[i:i + 2] for i in range(len(text) - 1))
        for col in seed.get("columns", []):
            hit = [ch.get("char") == ref[ch["id"]][0] for ch in col.get("chars", [])
                   if "excluded" not in (ch.get("doubts") or []) and ref.get(ch["id"], (None,))[0]
                   and not ref_missing(ref[ch["id"]][0])]
            agree = sum(hit) / len(hit) if hit else None
            remap = int(col.get("col", -1)) in remap_cols
            gap_ok = _gap_ok_ids(col, gap_ids, frags, bleeds, wides) if gap_ids else set()
            for ch in col.get("chars", []):
                if (ch.get("admit") and not remap) or "excluded" in (ch.get("doubts") or []):
                    continue
                cid = ch["id"]
                r, op = ref.get(cid, (None, None))
                o_top, o_prob = ocr_map.get(cid, (None, None))
                out[cid.split(":", 1)[1]] = Cell(id=cid, char=ch.get("char"), ref=r, ref_op=op, cands=cands.get(cid, []),
                                                 doubts=list(ch.get("doubts") or []) + ([PIN_REMAPPED_DOUBT] if remap else []), evidence=dict(ch.get("evidence") or {}),
                                                 pua_code=(ch.get("evidence") or {}).get("pua_code") or ch.get("pua_code"),
                                                 col_agree=agree, page_kind=kind,
                                                 ref_by_design=by_design or int(col.get("col", -1)) in none_cols or is_table_col(int(col.get("col", -1))), table_cell=is_table_col(int(col.get("col", -1))), gap_fill=cid in gap_ok and not r, frag=cid in frags, bleed=cid in bleeds, wide=cid in wides,
                                                 seg_verified=cid.split(":", 1)[1] in seg_verified or cid.split(":", 1)[1].rsplit(":", 1)[0] in seg_verified,
                                                 evict_verified=cid.split(":", 1)[1] in verified or cid.split(":", 1)[1].rsplit(":", 1)[0] in verified,
                                                 stage_gap="ref_corpus" if unreadable and not r else ("alt_cols" if int(col.get("col", -1)) in alt_gap else ""),
                                                 ref_hint=hints.get(cid) or None, ocr_top=o_top, ocr_prob=o_prob)
                if cid in at:          # 整理本前后文：缺字格回查私用码；其余格给 ref_suspect 比上下文
                    i = at[cid]
                    out[cid.split(":", 1)[1]].ref_left = "".join(c for _, c in seq[max(0, i - 20):i])
                    out[cid.split(":", 1)[1]].ref_right = "".join(c for _, c in seq[i + 1:i + 21])
    return out


#: 本列有这些切分疑问信号就不认 `gap_fill`（整列仍按 S01／S02 报）：切歪、夹注不匀、切分类细分。
_GAP_SEG_CODES = frozenset({"seg_defect", JIAZHU_UNEVEN})
_GAP_SEG_KINDS = (JIAZHU_UNEVEN, "merged", "clipped", "bleed", "frame_residue")


def _is_sub(ch: dict) -> bool:
    return bool(ch.get("sub")) or ch["id"].rsplit(":", 1)[-1][-1:].isalpha()


def _gap_ok_ids(col: dict, gap_ids, frags, bleeds, wides) -> set[str]:
    """`gap_fill` 认的格（本列里 `cell_ref_kind=gap` 的格中）：①本列没有切分疑问信号（含已放行的格：seg_defect／jiazhu_uneven 码、seg_kind 细分）；
    ②本格不是夹注半格、列内前后各一格也不是夹注（夹注段不认）；③本格和前后各一格没有半截格／宽扁格／溢墨旗。同 cv `char_decide_reasons._gap_ok_ids`。"""
    chars = col.get("chars", [])
    for ch in chars:
        if _GAP_SEG_CODES & set(doubt_codes(ch.get("doubts") or [])) or ((ch.get("evidence") or {}).get("seg_kind")) in _GAP_SEG_KINDS:
            return set()
    order = sorted(range(len(chars)), key=lambda i: (chars[i].get("slot") or 0, chars[i].get("sub") or ""))
    ok: set[str] = set()
    for k, i in enumerate(order):
        ch = chars[i]
        if ch["id"] not in gap_ids:
            continue
        near = [chars[j] for j in order[max(0, k - 1):k + 2]]
        if any(_is_sub(c) or c["id"] in frags or c["id"] in bleeds or c["id"] in wides for c in near):
            continue
        ok.add(ch["id"])
    return ok


def lib_counts(glyph_db) -> Callable[[str], int] | None:
    """字形库 SQLite（`output/glyph.db`）→ 每字刻例数（`glyphs.n_confirmed` 求和）。库不在就返回 None（不猜）。"""
    import sqlite3
    p = Path(glyph_db)
    if not p.exists() or p.stat().st_size == 0:
        return None
    n: Counter = Counter()
    con = sqlite3.connect(str(p))
    try:
        for ch, k in con.execute("select char, sum(n_confirmed) from glyphs group by char"):
            n[ch] += k or 0
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return lambda ch: n.get(ch, 0)


def lib_own_counts(glyph_db) -> Callable[[str], int] | None:
    """字形库 SQLite → 每字**本书版本**的刻例数（`glyphs.n_confirmed`，`edition_tag`＝`meta.book_edition`）。
    没有 `book_edition`（老库）就退回所有版本求和，同 `lib_counts`。库不在或读不了返回 None（不猜）。"""
    import sqlite3
    p = Path(glyph_db)
    if not p.exists() or p.stat().st_size == 0:
        return None
    n: Counter = Counter()
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        row = None
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
            row = con.execute("SELECT value FROM meta WHERE key='book_edition'").fetchone()
        if row and row[0]:
            q = con.execute("select char, sum(n_confirmed) from glyphs where edition_tag=? group by char", (row[0],))
        else:
            q = con.execute("select char, sum(n_confirmed) from glyphs group by char")
        for ch, k in q:
            n[ch] += k or 0
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return lambda ch: n.get(ch, 0)


def lib_split_counts(glyph_db) -> Callable[[str], tuple[int, int]] | None:
    """字形库 SQLite → 字 → (本书刻例数, 借来刻例数)。按 exemplars 数，借来的看 ``borrowed`` 表，字体域不算。
    库不在或读不了返回 None（不猜）。"""
    import sqlite3
    p = Path(glyph_db)
    if not p.exists() or p.stat().st_size == 0:
        return None
    own: Counter = Counter()
    bor: Counter = Counter()
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        has_b = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='borrowed'").fetchone()
        flag = ("e.instance_id IN (SELECT instance_id FROM borrowed)" if has_b else "0")
        for ch, b, k in con.execute(
                f"""SELECT g.char, {flag} AS b, count(*) FROM exemplars e JOIN glyphs g USING(glyph_id)
                    JOIN instances i USING(instance_id) JOIN sources s USING(source_id)
                    WHERE s.kind != 'font' GROUP BY g.char, b"""):
            (bor if b else own)[ch] += k
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return lambda ch: (own.get(ch, 0), bor.get(ch, 0))


def _default_are_variants():
    """异体判等：若可取到 cv ``variant_edge`` 则排除仅含 ``NEVER_SOURCES`` 的风险边（同 cv ``char_decide_reasons._are_variants``）。"""
    try:
        from .._cv import variant_edge as _ve

        def _is_non_never_variant(a: str, b: str) -> bool:
            ve = _ve(a, b)
            return bool(ve.has_edge and not ve.never_only)

        return _is_non_never_variant
    except Exception:  # noqa: BLE001 —— 旧 cv 没有 variant_edge 时退回 are_variants
        try:
            from .._cv import are_variants as _av
            return _av
        except Exception:  # noqa: BLE001 —— 异体表读不到就不判异体，落到后面的规则
            return None


#: cv 暂归一表之外、同一个字的写法（官宫宮 组里 宫宮 同字；cv guan 组 forms 没单列）
_EXTRA_SAME_WRITING = (frozenset("宫宮"),)


def _default_same_writing():
    """同一个字的不同写法：cv `PROVISIONAL[*].forms`（暂归一表，sheldon 定的同义写法）的并集判等。取不到 cv 返回 None（退回 are_variants）。"""
    try:
        from .._cv import groups_registry
        PROVISIONAL = groups_registry.PROVISIONAL
    except Exception:  # noqa: BLE001
        return None
    sets = [frozenset(p.forms) for p in PROVISIONAL.values()] + list(_EXTRA_SAME_WRITING)

    def same(a: str, b: str) -> bool:
        return a == b or any(a in f and b in f for f in sets)
    return same


def _default_edge_tier():
    """cv 异体边分型；旧 cv 没有就返回 None（V01 退回只看有没有边）。"""
    try:
        from .._cv import edge_tier as _et
        return _et
    except Exception:  # noqa: BLE001
        return None


#: 待收字登记表（私用码表里「已判定待收」的永久编号，一项一个 `来源:码位`）放在数据目录 `config/pua/glyph_pending_codes.json`
#: （`{"codes": [...]}`，随 `guji db sync` 进中心库；A31 11-05 定：不放语料版本，免得动 corpus 指纹、触发 CorpusDrift）。
#: 读不到＝空表＝一个都不算，全走 `ref_lacuna`，和改前一样。
GLYPH_PENDING_REL = ("config", "pua", "glyph_pending_codes.json")


def load_glyph_pending(data_root: Path | str | None = None) -> frozenset[str]:
    """读待收字登记表；数据目录取不到、文件不在、读不了都返回空集（不猜）。"""
    try:
        if data_root is None:
            from .._cv import data_root as _data_root     # cv 的数据目录（中心库工作区＝数据目录），不靠 corpus 路径推
            data_root = _data_root()
        f = Path(data_root).joinpath(*GLYPH_PENDING_REL)
        return frozenset(json.loads(f.read_text(encoding="utf-8")).get("codes") or [])
    except Exception:  # noqa: BLE001
        return frozenset()


#: 私用码码表（A24 11-06，一行一码：code「来源:码位」、verdict char/not_char/pending/open、char、orig、variant、cands…），
#: 和登记表同在数据目录 `config/pua/`，随 `guji db sync` 进中心库，不进指纹。现在只读、只在出单统计里报数，
#: **不参与原因判法**；登记表 `glyph_pending_codes.json` 由它导出，两份并存。
PUA_TABLE_REL = ("config", "pua", "pua_table.jsonl")


def load_pua_table(data_root: Path | str | None = None, pin: int | None = None) -> dict[str, dict]:
    """读私用码码表 → `{code: 行}`；数据目录取不到、文件不在返回空表，坏行跳过（不猜）。

    `pin`（缺省取数据目录 `config/book_defaults.yaml` 的 `pua_table_pin`）：钉了共享层版本就读共享层 `pua-wyg` 的
    `v<pin>`（只读副本，`guji db pull` 拉；读不到报错、不悄悄退回空表）；没钉读本书 `config/pua/pua_table.jsonl`。"""
    try:
        if data_root is None:
            from .._cv import data_root as _data_root
            data_root = _data_root()
        if pin is None:
            from ..ops.pua_table import PIN_KEY, parse_pin
            import yaml
            try:
                d = yaml.safe_load((Path(data_root) / "config" / "book_defaults.yaml").read_text(encoding="utf-8")) or {}
                pin = parse_pin(d.get(PIN_KEY)) if isinstance(d, dict) else None
            except (OSError, ValueError, yaml.YAMLError):
                pin = None
        if pin:
            import os
            from ..ops.pua_table import read_rows
            return read_rows(int(pin), branch=os.environ.get("GUJI_DATA_BRANCH") or "main")
        text = Path(data_root).joinpath(*PUA_TABLE_REL).read_text(encoding="utf-8")
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, dict] = {}
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("code"):
            out[str(row["code"])] = row
    return out


def pua_table_stats(table: dict[str, dict], glyph_pending: frozenset[str]) -> Counter:
    """码表的出单报数：总码数、各 verdict 数、登记表里有但码表不是 pending 的码数（两份应一致，不一致要报）。"""
    n: Counter = Counter()
    n["pua_table_codes"] = len(table)
    for row in table.values():
        n[f"pua_table_{row.get('verdict') or 'none'}"] += 1
    if table:
        n["pua_table_registry_mismatch"] = sum(1 for c in glyph_pending if (table.get(c) or {}).get("verdict") != "pending")
    return n


_RESOLVERS: dict[str, Callable[[str, str], str | None] | None] = {}


def pua_resolver(corpus: Path | str | None = None) -> Callable[[str, str], str | None] | None:
    """出单时用的私用码回查函数 `(整理本前文, 后文) -> "daizhige:U+XXXX" | None`；
    源文件读不到（或 cv 读源的 `utils.daizhige` 出错）时返回 None，调用方退回 `ref_lacuna`。"""
    try:
        if corpus is None:
            from .._cv import corpus_dir
            corpus = corpus_dir()
        key = str(Path(corpus).resolve())
    except Exception:  # noqa: BLE001
        return None
    if key not in _RESOLVERS:            # 五个源 jsonl 约 29 MB，建一次索引，同一语料目录只建一次
        _RESOLVERS[key] = _build_resolver(Path(corpus))
    return _RESOLVERS[key]


def _build_resolver(corpus: Path) -> Callable[[str, str], str | None] | None:
    try:
        from .pua_lookup import PuaIndex, resolve_pua_code
        files = sorted((corpus / "daizhige").glob("[0-9]*.jsonl"))
        if not files:
            return None
        idx = PuaIndex.from_source(files)
    except Exception:  # noqa: BLE001
        return None
    return lambda left, right: resolve_pua_code(idx, left, right)


#: 「疑整理本错」只读标记（A32 D01 深挖 11-06 提、协调者 11-06 定做；**只排序，不放行、不改字、不改原因**）：
#: 库首位字和整理本字各放进这一格的整理本上下文（前一字＋X、X＋后一字），在本册整理本里数相邻二字出现次数，
#: 整理本这一格自己的两次不算。库首位明显更通顺写 `ref`（疑整理本错，人审页置顶），整理本更通顺写 `lib`（疑库错，排后快过），
#: 分不出不写。整理本真错率约 3–6%（D01、L02、X01 实测），所以这只是让真错先被看到。
REF_SUSPECT_MIN = 2         # 库首位的上下文次数至少这么多才标「疑整理本错」
REF_SUSPECT_FIELD = "ref_suspect"


def ref_suspect(c: Cell, bigrams: Counter | None) -> str:
    """'ref'＝疑整理本错（库首位更通顺）；'lib'＝疑库错（整理本更通顺）；''＝分不出或不适用。"""
    if not bigrams or not c.has_ref or not c.top or c.top == c.ref or ref_missing(c.top):
        return ""
    left, right = c.ref_left[-1:], c.ref_right[:1]
    if not (left or right):
        return ""

    def score(x: str, self_ref: bool) -> int:
        n = 0
        for g in ((left + x) if left else "", (x + right) if right else ""):
            if g:
                n += max(0, bigrams[g] - (1 if self_ref else 0))
        return n

    s_ref, s_top = score(c.ref, True), score(c.top, False)
    if s_top >= REF_SUSPECT_MIN and s_top > 2 * s_ref:
        return "ref"
    if s_ref > s_top:
        return "lib"
    return ""


#: 己已巳、日曰两个字组的文意模型文件（书层 `config/groups/l2model/<组>.json`）和各自的字
L2_MODEL_GROUPS = {"jys": "己已巳", "ry": "日曰"}


def stage_gap_chars(cfg_dirs, wenyi_groups: dict | None = None, book: str = "") -> dict[str, str]:
    """书层字组缺件 → {字: C01 detail}。`cfg_dirs`（工作区／数据目录，只要其中之一有 `config/groups/` 就认；**都没有这个目录＝没拉配置，不知道，返回空，不猜**）：
      - 没有 `config/groups/book_prompt.json` → 文意字组（`wenyi_groups`＝{组 id: 字集}）的字落 `group_prompt:<组>`（文意 L3 整组静默跳过）；
        `book` 这一册钉的 cv 会由书层 `book_title` 自动填书名时（≥0.12.53）不算缺；
      - 没有 `config/groups/l2model/jys.json`／`ry.json` → 己已巳／日曰落 `group_model:<组>`。
    同一个字先到先得（提示词缺件优先）。体检脚本：guji-agent `plugins/guji/scripts/near_groups_readiness.py`。"""
    dirs = [Path(d) / "config" / "groups" for d in (cfg_dirs or ()) if d]
    dirs = [d for d in dirs if d.is_dir()]
    if not dirs:
        return {}
    has = lambda rel: any((d / rel).is_file() for d in dirs)      # noqa: E731
    out: dict[str, str] = {}
    from .. import book_prompt
    text = lambda p: p.read_text(encoding="utf-8") if p.is_file() else ""      # noqa: E731
    titled = any(book_prompt.ok(False, text(d.parent / "book_defaults.yaml"), book_prompt.cv_pin(text(d.parents[1] / "books" / f"{book}.yaml")))
                 for d in dirs)
    if not has("book_prompt.json") and not titled:
        for gid, chars in (wenyi_groups or {}).items():
            for ch in chars:
                out.setdefault(ch, f"group_prompt:{gid}")
    for gid, chars in L2_MODEL_GROUPS.items():
        if not has(f"l2model/{gid}.json"):
            for ch in chars:
                out.setdefault(ch, f"group_model:{gid}")
    return out


def reasons_for_pending(doc: dict, products_dir, book: str, *, glyph_db=None, are_variants=None, glyph_pending=None,
                        pua_resolve=None, stats=None, suspect=True, gap_chars=None, verified: set[str] | None = None, seg_verified: set[str] | None = None) -> dict[str, tuple[R, str]]:
    """待审单 `doc` 的每格 → (原因, 细节)。产物里找不到的格（如复审格）只用单上的字段判，判不出就 `unknown`。

    `suspect`（缺省开）：顺手在 `doc` 的格上写只读标记 `ref_suspect`（见 `ref_suspect()`；分不出就删掉旧值），
    `stats` 里记 `ref_suspect_ref`／`ref_suspect_lib`。只排序用，不影响原因。

    `stats`（可选 Counter）：`glyph_pending_by_window` 记「按窗口回查判成待收字」的格数——待收字不派人审，
    回查错了格会被悄悄藏起来，出单报告要单列这个数，第一次上线抽 20 格看图。"""
    tier = same_writing = None
    if are_variants is None:
        are_variants, tier = _default_are_variants(), _default_edge_tier()
        same_writing = _default_same_writing()
    bigrams: Counter | None = Counter() if suspect else None
    prod = book_cells(products_dir, book, bigrams=bigrams, verified=verified, seg_verified=seg_verified)
    cells: list[Cell] = []
    for x in doc.get("cells", []):
        key = x["cell"].split(":", 1)[1] if x["cell"].count(":") >= 3 else x["cell"]
        c = prod.get(key) or Cell(id=f"{book}:{key}", char=None, ref=((x.get("ref") or {}).get("c") or x.get("refc")),
                                  doubts=list(x.get("why") or []))
        c.recheck, c.note, c.cls = bool(x.get("recheck")), str(x.get("note") or ""), x.get("cls")
        if x.get("seg_kind"):
            c.seg_kind = str(x["seg_kind"])
        if x.get("src"):
            c.src = str(x["src"])
        if x.get("pua_code"):
            c.pua_code = str(x["pua_code"])
        if x.get("recheck_origin"):
            c.recheck_origin = str(x["recheck_origin"])
        cells.append(c)
    if glyph_pending is None:
        glyph_pending = load_glyph_pending()
        if not glyph_pending and stats is not None:
            stats["glyph_pending_registry_missing"] = 1   # 登记表没读到：全走 ref_lacuna，出单报告要提示
    if stats is not None:       # 码表只读报数，不影响判法
        stats.update(pua_table_stats(load_pua_table(), glyph_pending))
    if glyph_pending:           # 登记表是空的就不必回查（和改前一样，没有任何变化）
        if pua_resolve is None:
            pua_resolve = pua_resolver()
        for c in cells:
            if (pua_resolve and not c.pua_code and ref_missing(c.ref) and (c.ref_left or c.ref_right)
                    and not any(0xE000 <= ord(q) <= 0xF8FF or ord(q) >= 0xF0000 for q in c.ref)):    # 参校字本身是私用码（史記）不回查殿本源（A24 R01）
                c.pua_code = pua_resolve(c.ref_left, c.ref_right)
                if c.pua_code and c.pua_code in glyph_pending and stats is not None:
                    stats["glyph_pending_by_window"] += 1    # 按窗口回查判成待收字的格数（风险提示：回查错了格会被悄悄藏起来，出单报告要单列）
    ctx = build_context(cells, lib_n=lib_counts(glyph_db) if glyph_db else None, are_variants=are_variants,
                        lib_split=lib_split_counts(glyph_db) if glyph_db else None, glyph_pending=glyph_pending,
                        lib_own=lib_own_counts(glyph_db) if glyph_db else None,
                        edge_tier=tier, same_writing=same_writing, gap_chars=gap_chars, ws=_ws_of_products(products_dir))
    out = {}
    for x, c in zip(doc.get("cells", []), cells):
        r = classify(c, ctx)
        out[x["cell"]] = (r, detail_of(r, c, ctx))
        k = kind_of(r, c, ctx)                    # 细分型（P01）：manager 自判路径也写，不只 cv 直写（史記 0.7.x 老包 land 后 ref_ocr_diff 没有 kind）
        if k:
            x["pending_reason_kind"] = k
        else:
            x.pop("pending_reason_kind", None)
        if suspect:
            v = ref_suspect(c, bigrams)
            if v:
                x[REF_SUSPECT_FIELD] = v
                if stats is not None:
                    stats[f"ref_suspect_{v}"] += 1
            else:
                x.pop(REF_SUSPECT_FIELD, None)
    return out


def stamp(doc: dict, reasons: dict[str, tuple[R, str]]) -> Counter:
    """把原因写进待审单每格：`pending_reason`（必有，判不出 `unknown`）、`pending_reason_detail`（有才写）。返回计数。"""
    n: Counter = Counter()
    for x in doc.get("cells", []):
        r, d = reasons.get(x["cell"], (R.UNKNOWN, ""))
        x["pending_reason"] = r.value
        if d:
            x["pending_reason_detail"] = d
        else:
            x.pop("pending_reason_detail", None)
        n[r.value] += 1
    return n


def stamp_cards(cards: list[dict], cells: list[Cell], *, glyph_db=None, are_variants=None, glyph_pending=()) -> None:
    """控制台待审卡（`review/cards.py`）每张带 `pending_reason`／`pending_reason_detail`，与出单同一套判法。

    `cells` 与 `cards` 一一对应；整页／整列对不上按这批卡自己数（与待审单按整单数同口径）。"""
    tier = same_writing = None
    if are_variants is None:
        are_variants, tier = _default_are_variants(), _default_edge_tier()
        same_writing = _default_same_writing()
    ctx = build_context(cells, lib_n=lib_counts(glyph_db) if glyph_db else None, are_variants=are_variants,
                        lib_split=lib_split_counts(glyph_db) if glyph_db else None, glyph_pending=glyph_pending,
                        lib_own=lib_own_counts(glyph_db) if glyph_db else None,
                        edge_tier=tier, same_writing=same_writing)
    for card, c in zip(cards, cells):
        r = classify(c, ctx)
        card["pending_reason"] = r.value
        d = detail_of(r, c, ctx)
        if d:
            card["pending_reason_detail"] = d
        k = kind_of(r, c, ctx)
        if k:
            card["pending_reason_kind"] = k
