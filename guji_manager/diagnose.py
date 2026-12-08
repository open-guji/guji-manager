"""新书体检：按待审原因的分布给出「往哪努力」的信号（A24，2026-11-04，sheldon 定长期计划 G1）。

框架见 ai-team `domain/CV/规划/形近字领域-长期计划与总览-草稿-2026-11-04.md` 第三节「新书诊断表」：
每类原因分 A 易（开开关、看图核字对，书项目自己做）／B 中期（新算法、本书标注，报 CV4 排期）／C 暂不看（定人审或留后）。

纯函数：只看 `pending_stats.analyse` 给的每格一行（含 pending_reason、conc、ref、top、tok），不连库。
阈值是经验值（殿本 r4、史記／全唐文 11-02 三份单子定的），信号只是方向提示，动手前仍要抽样看图。
"""
from __future__ import annotations

import unicodedata
from collections import Counter

#: 占比门槛
SEG_SHARE = 0.25          # 切分类超过这个比例，先当版式问题
LIB_SHARE = 0.10          # 「库里没有」超过这个比例才看是不是借来的字形不像
LIB_COMMON_N = 30         # 整理本字库样本 ≥ 这个数算常用字
LIB_COMMON_SHARE = 0.30   # 常用字占「库里没有」的比例超过它 → 借来的字形不像
LIB_REPEAT_N = 3          # 没给字形库时：同一个整理本字在「库里没有」里反复出现 ≥ 这个数，当作常用字
GROUP_SHARE = 0.10
PAIR_SHARE = 0.08
SYMBOL_SHARE = 0.30
OCC_SHARE = 0.05

SEG = {"seg_page_unaligned", "seg_col_unaligned", "col_width_out_of_band", "seg_defect"}
OCC = {"occluded_with_ref", "occluded_no_ref"}
GROUP = {"group_abstain", "group_conflict", "group_demoted", "group_ref_dissent", "group_weak", "group_unconfirmed"}
PAIR = {"variant_pair", "near_form_guard"}
_SHAPE_TOK = ("ids", "margin", "hog", "unet", "shape", "stroke")
_CTX_TOK = ("ctx", "l1", "l2", "llm", "context")


def is_symbol(ch: str | None) -> bool:
    """非汉字的单个字符（○、●、△…）。"""
    if not ch or len(ch) != 1:
        return False
    name = unicodedata.name(ch, "")
    return "CJK UNIFIED" not in name and "CJK COMPATIBILITY IDEOGRAPH" not in name and unicodedata.category(ch) != "Co"


def _top(counter: Counter, k: int = 8) -> str:
    return "、".join(f"{a} {b}" for a, b in counter.most_common(k))


def signals(rows: list[dict], lib_n=None) -> list[dict]:
    """→ [{sig, n, share, why, todo, tier, who}]，只列命中的信号，按格数从多到少。"""
    n = len(rows) or 1
    by = Counter(r.get("pending_reason") or "unknown" for r in rows)
    out: list[dict] = []

    def add(sig, k, why, todo, tier, who):
        out.append({"sig": sig, "n": k, "share": k / n, "why": why, "todo": todo, "tier": tier, "who": who})

    seg = [r for r in rows if r.get("pending_reason") in SEG]
    if len(seg) / n >= SEG_SHARE:
        pages = Counter(f"{r['vol']}p{str(r['cell']).split(':')[0]}" for r in seg)
        whole = sum(1 for r in seg if r.get("conc") == "整页")
        add("版式／切分为主", len(seg), f"整页成片 {whole} 格；最多的页：{_top(pages, 6)}",
            "不是识字问题：先和 CV2 定页型（表页、书衣、考證页），整页走人审或跳过；形近字线先不动", "A–B", "CV2＋书项目")

    lm = [r for r in rows if r.get("pending_reason") == "lib_missing"]
    if len(lm) / n >= LIB_SHARE:
        refs = Counter(r.get("ref") for r in lm if r.get("ref"))
        if lib_n:
            common = sum(k for ch, k in refs.items() if lib_n(ch) >= LIB_COMMON_N)
            hit, why = common / max(len(lm), 1) >= LIB_COMMON_SHARE, f"整理本字在库里已有 ≥{LIB_COMMON_N} 例的占 {common / max(len(lm), 1):.0%}"
        else:
            rep = sum(k for _, k in refs.items() if k >= LIB_REPEAT_N)
            hit, why = rep / max(len(lm), 1) >= LIB_COMMON_SHARE, f"反复出现 ≥{LIB_REPEAT_N} 次的整理本字占 {rep / max(len(lm), 1):.0%}（没给 --glyph-db，按重复度估）"
        if hit:
            add("借来的字形不像这本书", len(lm), f"{why}；{_top(refs)}",
                "常用字也认不出，说明刻风不同：本书刻例点选补库；该字体族没有就建族（cv#897）", "B", "书项目＋CV3／CV4")
        else:
            add("真生僻字多（第一次进库）", len(lm), f"{why}；{_top(refs)}",
                "第一次进库原则上人裁：走成批审页，审完即入库", "C", "人审")

    gr = [r for r in rows if r.get("pending_reason") in GROUP]
    if len(gr) / n >= GROUP_SHARE:
        groups = Counter(r.get("key") or "?" for r in gr)
        toks = Counter(t for r in gr for t in (r.get("tok") or "").split(",") if t)
        shape = sum(k for t, k in toks.items() if any(s in t.lower() for s in _SHAPE_TOK))
        ctx = sum(k for t, k in toks.items() if any(s in t.lower() for s in _CTX_TOK))
        add("字组弃权／打架多", len(gr), f"组：{_top(groups)}；疑问码字形类 {shape}、文意类 {ctx}",
            "字形组（门 辶 xjz 于千子干）→ 本书标注、重训模板（B）；文意组 → 先开 group_flow_llm，再进只读文意终审（A→B）",
            "A→B", "CV4＋书项目")

    pr = [r for r in rows if r.get("pending_reason") in PAIR]
    if len(pr) / n >= PAIR_SHARE:
        pairs = Counter(f"{r.get('ref') or '∅'}/{r.get('top') or '?'}" for r in pr)
        add("异体／形近字对多", len(pr), f"整理本/机器：{_top(pairs, 10)}",
            "按字对每对抽 10 格看图：整理本总对的同义对写 follow_ref_variants、不同义对写 follow_ref_seen；"
            "整本可信的书把参校本 accuracy 标 high／very_high、script 标 faithful（cv 由此推出 reference_trust 与照录异体）", "A", "书项目")

    gap = [r for r in rows if r.get("pending_reason") == "ref_gap"]
    sym = Counter(r.get("top") for r in gap if is_symbol(r.get("top")))
    if gap and sum(sym.values()) / len(gap) >= SYMBOL_SHARE:
        add("整理本空位、图上是符号", sum(sym.values()), f"机器读到：{_top(sym)}",
            f"书级开 seed_admit.symbol_ref_blank: \"{''.join(c for c, _ in sym.most_common(3))}\"，从 seed_admit 重落", "A", "书项目")

    occ = [r for r in rows if r.get("pending_reason") in OCC]
    if len(occ) / n >= OCC_SHARE:
        pages = Counter(f"{r['vol']}p{str(r['cell']).split(':')[0]}" for r in occ)
        add("遮挡多", len(occ), f"{len(pages)} 页；最多的页：{_top(pages, 6)}",
            "先看是不是真印章：纸面噪点当成大印的书，配 seal_detect.stain_pages（真印页才列），从 seal_detect 重跑", "A", "书项目＋GM4")

    # 11-05 用户定：己已巳、日曰折叠（图上匹配组内任一字都算对），不再单列「留到标点阶段」；其他极难形近照旧要分开
    hp = [r for r in rows if r.get("pending_reason") == "hard_pair"]
    fold = [r for r in hp if _folded(r.get("ref"), r.get("top"))]
    if fold:
        add("折叠组（己已巳、日曰）", len(fold), "`hard_pair`，整理本字与机器首选同在折叠组",
            "按 11-05 折叠口径，整理本字在组内就放行（管线侧待 CV4 实现）", "A", "CV4")
    if len(hp) > len(fold):
        add("其他极难形近", len(hp) - len(fold), "`hard_pair`", "近形决胜 near_shape 等（CV4 定开不开）", "B", "CV4")

    for reason, sig, todo, tier, who in (
        ("variant_form_open", "同义写法待定", "出码位看图页请 sheldon 定码位结局（暂归一／照录／按参校本取字）", "A", "书项目"),
        ("ref_lacuna", "整理本缺字（〓／私用码）", "新图源文本层取字、私用码统一码表；剩下的人审", "A–B", "CV4"),
        ("lib_sparse_agree", "刻例太少但与整理本一致（本书库 1～2 例）", "人裁：同字全书一卡，走成批审页；放行规则待 L03 benchmark", "C", "人审"),
    ):
        if by.get(reason):
            add(sig, by[reason], f"`{reason}`", todo, tier, who)

    return sorted(out, key=lambda d: -d["n"])


#: T7（2026-12-06，汉书册 01 实测）新增信号的门槛：待审大头不是开关问题，而是「三者同字／刻例少／非正文页」三类
AGREE_MIN = 8             # 机器首选＝整理本字却仍待审的格数 ≥ 这个才出建议
AGREE_SHARE = 0.10
SPARSE_MIN = 8            # 刻例少（lib_missing＋lib_sparse_*）格数 ≥ 这个才出建议
SPARSE_SHARE = 0.10
NONBODY_MIN = 10          # 非正文页待审格数 ≥ 这个才出建议
DENSE_PAGE_MIN = 5        # 页内正文待审格数 ≥ 这个算「整页成片」（前移登记 F-GM4-1206f：这类页占 live 待审 48%）
SPARSE = {"lib_missing", "lib_sparse_dissent", "lib_sparse_agree"}
AGREE_REASONS = ("ref_gap", "hard_pair", "lib_sparse_dissent", "lib_sparse_agree")

FOLD_GROUPS = ("己已巳", "日曰")


def _folded(a, b) -> bool:
    """两字同在一个折叠组（11-05 用户定：己已巳、日曰图上分不开，算同一个）。"""
    return bool(a and b) and any(a in g and b in g for g in FOLD_GROUPS)


def _page_key(r: dict) -> tuple[str, str]:
    return str(r.get("vol") or ""), str(r.get("cell") or "").split(":")[0]


def dense_pages(rows: list[dict], min_cells: int = DENSE_PAGE_MIN) -> list[dict]:
    """页级体检（前移登记 F-GM4-1206f，GM2 12-07）：页内正文待审 ≥ ``min_cells`` 格的页，按格数从多到少。

    只算正文格（``kind`` 为空或 body）；格号 ``页:列:格``，页取第一段，册在 ``vol`` 列。
    这类页多半是整页切分／对位出了问题（脉经 2:18 一页 96 格、北行 1:56 18 格），逐格送审不划算，
    出 v0.1 前整页回 2b 切分／1d 对位复核，修好整页再出单。只读，不改判定。"""
    by: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        if (r.get("kind") or "body") != "body":
            continue
        by.setdefault(_page_key(r), []).append(r)
    out = []
    for (vol, page), rs in by.items():
        if len(rs) < min_cells:
            continue
        reasons = Counter(r.get("pending_reason") or "unknown" for r in rs)
        seg = sum(k for x, k in reasons.items() if x in SEG)
        occ = sum(k for x, k in reasons.items() if x in OCC)
        out.append({"vol": vol, "page": page, "n": len(rs), "seg": seg,
                    "cols": len({str(r.get("cell")).split(":")[1] if ":" in str(r.get("cell")) else "" for r in rs}),
                    "reasons": _top(reasons, 4),
                    "to": ("2b 切分" if seg * 2 >= len(rs) else
                           "2b 遮挡（印章／污迹页，核 seal_detect 与钉 blank）" if occ * 2 >= len(rs) else
                           "2b 切分／1d 对位（先看图定成因）")})
    return sorted(out, key=lambda d: (-d["n"], d["vol"], d["page"]))


def extra_signals(rows: list[dict], nonbody: list[dict] | None = None, lib_n=None) -> list[dict]:
    """T7：汉书册 01 的 167 个待审格里，原有信号只覆盖 ~3 条；这里补三类（只读、只给方向，不改任何判定）：

    - 三者同字：机器首选＝整理本字却仍在待审（`ref_gap`、同字的 `hard_pair`、`lib_sparse_*` 里 ref＝top）。
      这类放不放行是判定规则（GM3／CV4）的事，suggest 只量出来、列出字，报 Book 由 sheldon 拍板。
    - 刻例少：`lib_missing`＋`lib_sparse_*` 按「整理本字」合并，格数→字数，走成批点选补库（一字一卡）。
    - 非正文页（名册等）待审：`nonbody`（cells.tsv 里 kind≠body 的格）不进正文诊断，按页聚拢后单列，先确认页型。
    """
    n = len(rows) or 1
    out: list[dict] = []

    def add(sig, k, why, todo, tier, who, **kw):
        out.append({"sig": sig, "n": k, "share": k / n, "why": why, "todo": todo, "tier": tier, "who": who, **kw})

    agree = [r for r in rows if r.get("pending_reason") in AGREE_REASONS and r.get("ref") and r.get("ref") == r.get("top")]
    if len(agree) >= AGREE_MIN and len(agree) / n >= AGREE_SHARE:
        by = Counter(r["pending_reason"] for r in agree)
        chars = Counter(r["ref"] for r in agree)
        add("三者同字仍待审", len(agree), f"机器首选＝整理本字：{_top(by)}；字：{_top(chars)}",
            "放行规则要改（如 ref_gap 三者一致写 AI 分析不放行、同字 hard_pair 折叠放行），属判定算法：报 Book 由 sheldon 拍板，书项目不自己开", "B", "GM3／CV4",
            by_reason=dict(by), candidates=[c for c, _ in chars.most_common(20)])

    sp = [r for r in rows if r.get("pending_reason") in SPARSE]
    if len(sp) >= SPARSE_MIN and len(sp) / n >= SPARSE_SHARE:
        refs = Counter(r.get("ref") or r.get("top") or "?" for r in sp)
        add("刻例太少（缺样本）", len(sp), f"{len(sp)} 格只涉及 {len(refs)} 个字；{_top(refs)}",
            "按字合并成批：同字全书一张卡，人裁后入库（刻例补上，后续同字自动放行）；别按格一个个审", "C", "人审＋书项目",
            n_chars=len(refs), candidates=[c for c, _ in refs.most_common(30)])

    dp = dense_pages(rows)
    if dp:
        k = sum(d["n"] for d in dp)
        add("整页成片待审", k, f"{len(dp)} 页各 ≥{DENSE_PAGE_MIN} 格；最多的页："
            + "、".join(f"{d['vol']}:{d['page']}（{d['n']}）" for d in dp[:5]),
            "出 v0.1 前页级体检：这些页整页回 2b 切分／1d 对位复核（先抽 3 页看图定成因），修好整页再出单；"
            "清单见 round-check 包 pages.tsv", "A", "书项目＋CV2",
            pages=[f"{d['vol']}:{d['page']}" for d in dp[:20]])

    nb = nonbody or []
    if len(nb) >= NONBODY_MIN:
        pages = Counter(str(r["cell"]).split(":")[0] for r in nb)
        top_pages = pages.most_common(5)
        whole = sum(1 for r in nb if r.get("conc") in ("整页", "整列"))
        add("非正文页待审", len(nb), f"{len(pages)} 页；最多的页：{_top(Counter(dict(top_pages)), 5)}；整页／整列 {whole} 格；"
            f"原因：{_top(Counter(r.get('pending_reason') or 'unknown' for r in nb), 4)}",
            "先确认这些页的页型（名册、表页）：册 yaml `page_kinds` 是否对；名册页字少而生，走单独成批审页，别混进正文放行率", "A–B", "书项目＋CV2",
            pages=[p for p, _ in top_pages])
    return sorted(out, key=lambda d: -d["n"])


def render(rows: list[dict], lib_n=None) -> list[str]:
    sg = signals(rows, lib_n)
    out = ["## 零·二、诊断信号（往哪努力）", "",
           "按 ai-team `domain/CV/规划/形近字领域-长期计划与总览-草稿-2026-11-04.md` 第三节自动判。"
           "档：A 易（书项目先做）／B 中期（报 CV4 排期）／C 暂不看。信号只是方向，动手前先抽样看图。", ""]
    if not sg:
        return out + ["没有命中的信号。", ""]
    out += ["| 信号 | 格数 | 占比 | 依据 | 往哪努力 | 档 | 谁 |", "|---|---|---|---|---|---|---|"]
    for d in sg:
        out.append(f"| {d['sig']} | {d['n']} | {d['share']:.1%} | {d['why']} | {d['todo']} | {d['tier']} | {d['who']} |")
    return out + [""]
