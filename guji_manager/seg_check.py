"""`guji seg check`：切分核查一条命令（A22，2026-11-12，《切分三方向》第 2 步）。

并了三套东西：SJ 史記切分快筛（原 `tools/seg_check/`，SJ 11-12 同意并入、命令留别名）、cv `scripts/seg_screen.py`
（edge_ink、orphan、整页列网…）、待审原因码。**判据都在 cv `eval/seg_screen.py`**，跑法在 cv `eval/seg_screen_run.py`；
本模块只做汇总：按列给 类（结构／装饰／对位）与 处置，出列清单、需看图的整列缩略图和报告。

处置（SJ 第 7 条，按看图先后排）：
- 钉子未生效：中心库有钉子、本页产物没用上（产物早于钉子），要从 row_segment 重跑；
- 格号不符：钉子列 cell_shrink 出的格号集合 ≠ 钉子（钉子列只比格号、不跑墨账，SJ 第 5 条）；
- 版式不符：非钉子列格位表格数 ≠ 实出（格数同只编号不同判过、只计数，SJ 第 4 条）；
- 需钉子：结构类 flag（漏切块、夹注并格 JZW、格高离群＝并格／拆格、列首列尾漏墨 edge_ink、格高对整页 PITCH、
  夹注半格宽 HALF、同字对照并格 MERGED／切笔 CLIP、格线劈字 CUT＝cv cut_through，过了 U-Net 归属裁判（弱档 CUT_WEAK 只当提示「劈字弱·笔画相触」）；
  对位串错 ALIGN＝cv align_drift，一列里连续对不上参校字、劈或并后整列错一格（史記 R017，11-14）；同页报出 ≥3 列的
  （cv 标 page）记 ALIGN_PAGE，只当提示「对位串错·整页」（透印、版式、整页没对上，SJ 抽看）；册配置
  `reference_profile` 声明为 text／none（没有逐列参校）的页上只报 pair（和 page）的记 ALIGN_NOREF，只当提示
  「对位串错·无逐列参校」（全唐文碑誌页放行少、凑够 pair 门槛，切分对，11-17 b1 闸 039:78:1）；split／run 照算结构。
  字内落缝 GAP＝cv inner_gap：格线挨着对不上参校字且没放行的格、落在字内窄白缝（宮的两口之间、主／言的点与身之间），
  旁边另有宽得多的字缝，上下两格各带半个字（史記 R002，11-14）；钉子列也查，报出记「已钉·复核」；
  不按 A6／A9 原因码排除：劈出来的那格整理本本来就没字，r59 切分线钉的 23 列报出里 17 列带 A6／A9；R016 参校本缺字的 10 列只报 1 列）；
- cv丢笔（2026-11-18，全唐文 R033／R038）：格位对、墨被清理步骤丢了——清界行把字笔抹了（ERASE，cv erased：「十」剩「亠」、
  「恪」丢忄），或字所在那几行有成块墨落在所有字框外（DROP，cv bbox_drop：单字成列「制」丢刂）。覆盖行修不了 ERASE，要查 cv（书级开关
  `column_warp.inner_bar_span`、`cell_shrink.long_rule_outer_only`）；DROP 也可能是整字被判成半格（「使」的亻在半格框外），
  那种看图补覆盖行；排在需钉子之前，切分不回退闸照结构类算；
- 字块格高离群 CTALL（2026-12-02，并入 `seg premain` 的 TALL）：cell_shrink 字块高 ≥ 本列正文字块中位 × 1.6，权重同 TALL，算结构。
  cv `cell_size` 只比 row_segment 格高（≥1.7×），格框没并、字块并了两字时漏（脉经 2 册 69:5「發熱」「小堅」格高仅 1.5×）。
  量过：脉经 2 册多标 2 列（1 真错 1 误报）、脉经 1 册 0、史記 42 册 1 列；`--no-cell` 时不算。
- 夹注半格宽异常 JZN／夹注并成正文格 JZFLAT（2026-12-10，几何即可、不要列图）：a/b 两半宽度比 < 0.6；正文字块宽高比 ≥ 1.5、宽 ≥ 150px 且机器没放行（排除王八玉入二三一士土工），权重 3，算结构。
  全唐文 1–120 册抓出夹注并格约 70 格、窄半格约 13 格。没有列图时 cv 把看图类检查整列跳过，现在会按册打 ⚠️（`no_column_image`）。
- 原因码·看图：只有切分／对位类待审原因码（A1/A3/A4/A5/A6/A9）；
- 已钉·复核：钉子列上有结构类 flag。钉子＝中心库人裁 manual-cells，加上册配置 `row_segment.page_map_overrides`
  （corpus 下 jsonl）里带 `cuts` 或 `slots` 的覆盖行（人核过的格线／格位，`drop` 行不算；全唐文 11-17）；
- 对位（○）：列里有○、原因码来自整理本不录○（只列不报，SJ 第 6 条）；
- 末格框线少一格 TAILF（2026-12-29，三史 SCADA）：cv `tail_frame`——末格只框住下版框线、其余格全满，整理本却说末格有字，
  丢了列首字或两字并一格（66 列看图全错），权重 5，算结构。
- 格高·参校证实：只有格高／半格宽离群、但参校字落在字形匹配前 3 名且邻格无反证的格（cv `geo_ref_ok`，2026-11-13 史記 R011／R013），
  只列不算结构、不挡闸；写本册抽看用（SJ 11-14：R011 那批里混有真错）；
- 带框线·看图（2026-12-10 CV2 起）：只有列端版框 Fend、同字对照带框 FRAME／FRAME_HEAVY（不再当装饰），字框里带着下（上）版框线；
  修法多是升 cv（end_rule_trim／manual_ink_fit）重切 cell_shrink，不是钉子；进 LOOK（硬闸要处置或放行），不进 STRUCT_ACTS（不回退闸不计）；
- 公用清格：只有装饰类 flag（FOR／Fpatch／Lh／Lv／端格只有框线 FRAME_ONLY／邻格笔画溢入 BLEED，未量过）；
- 点名跳过、卷首页：书配置点名的页、卷首几页单列（SJ 第 3 条）；
- 书级提示：书级口径里只当提示的旗（`BOOK_HINT_FLAGS`／`seg_check.hint_flags`，史記写本的 BLOCK），只有这类旗的列。

分档（CV2 2026-12-22，文渊阁列级切错概率；`列清单.tsv` 多两列「档」「切对概率」）：
- 切对概率＝cut_gate 落的 `col_score`（`row_segment_gate_manifest.columns[].col_score`；`quality_calib: wenyuange` 时是 W 型列表
  `col_wenyuange.json`，其余系数表的 col_score 未按此口径验过，同样读出但分档阈值按文渊阁表标定）；没有 col_score 的列留空。
- 档 A「必处置」：处置是结构类（`STRUCT_ACTS`：需钉子、格号不符、版式不符、钉子未生效、cv丢笔），或切错概率 ≥ `TIER_A_P`（0.30）；
  档 B「优先看」：其余需看图的处置（`LOOK`），或切错概率 ≥ `TIER_B_P`（0.10）；档 C「抽看」：其余有旗的列（公用清格、提示类、已钉）。
  非正文页「−」。档内：A 档按原处置顺序、再按切错概率降序；B／C 档先按切错概率降序，再按原处置顺序（想抽样就从 B、C 档头上取）。
- 书配置 `seg_check.score_look: 0.10`（缺省关）：没有任何旗、但切错概率 ≥ 该值的列另记一行，处置「分数·看图」（进 `LOOK`，硬闸要处置或放行）。
  只在有文渊阁列表的册上开；阈值怎么取见 ai-team domain/CV/A22/文渊阁切分质量模型-2026-12-22/（≥0.10 召回约 72%，≥0.30 查准约 67%）。

书配置（工作区 `workspace.yaml`）：

```yaml
seg_check:
  head_pages: 3                       # 每册前几页当卷首页单列（缺省 0）
  skip: {"01": "39-52,54,121,127,138-139", "04": "124"}   # 点名跳过的页：年表、卷首题署、整页御题印…
  clip_end_low: true                  # 末格 CLIP 且边线压墨 0 只当提示（缺省关；殿本）
  hint_flags: [BLOCK]                 # 这本书只当提示的旗（缺省按 BOOK_HINT_FLAGS：史記 BLOCK；[] 全按结构）
  score_look: 0.10                    # 无旗但切错概率 ≥ 此值的列也出一行「分数·看图」（缺省关；要 cut_gate 开 quality_calib: wenyuange）
```

同字对照切坏检测（2026-11-12 并进来，`--no-defect` 关）：`review/seg_defect.book_flags`，殿本尺子
（open-guji-dataset char-segmentation/frame-end-crop）上切笔查全 0.69、带框 0.60；表 `筛查/seg_defect.tsv`。

召回尺子：`guji seg ruler` 从中心库人裁（manual-cells、column-slots、抬头、拖线、solo-notes）列出人修过的列和修的时间；
`guji seg check --recall <尺子.tsv>` 只拿「修在本页产物之后」的列（产物里错还在）量各检查的查全。
"""
from __future__ import annotations
from .products_io import decide_dir
from .products_io import layer_strict
from .products_io import decide_pages

import collections
import csv
import json
import os
import sys
from pathlib import Path

SEG_CAUSES = {"A1", "A3", "A4", "A5", "A6", "A9"}
COSM_FLAGS = ("FOR", "Fpatch", "Lh", "Lv", "FRAME_ONLY", "BLEED")
#: 列端／字框带版框线（Fend＝列端版框、FRAME／FRAME_HEAVY＝同字对照带框）：字框里带着下（上）版框线，不是装饰，
#: 单列 处置「带框线·看图」（CV2 12-10，全唐文 054 有 278 个列端格带清晰下框线都被当装饰放过）
FRAME_FLAGS = ("Fend", "FRAME", "FRAME_HEAVY")
#: 同字对照切坏检测（review/seg_defect）的 seg_kind → 列清单里的 flag
DEFECT_FLAG = {"merged": "MERGED", "clipped": "CLIP", "bleed": "BLEED", "frame_residue": "FRAME"}
RULER_SHARDS = {
    "manual-cells": "char-segmentation/manual-cells",
    "column-slots": "char-segmentation/column-slots",
    "head-raise": "char-segmentation/head-raise-columns",
    "touching-cuts": "char-segmentation/touching-cuts",
    "solo-notes": "char-segmentation/solo-notes",
}
LOOK = ("钉子未生效", "格号不符", "版式不符", "cv丢笔", "需钉子", "已钉·复核", "原因码·看图", "单旗CLIP·看图", "带框线·看图", "分数·看图")
ORDER = {"钉子未生效": -1, "格号不符": 0, "版式不符": 0.5, "cv丢笔": 0.8, "需钉子": 1, "原因码·看图": 1.7, "单旗CLIP·看图": 1.8, "带框线·看图": 1.9, "分数·看图": 1.95, "已钉·复核": 2, "对位（○）": 3,
         "公用清格": 4, "格高·参校证实": 4.5, "非正文页（不处理）": 4.55, "对位串错·整页": 4.6, "对位串错·无逐列参校": 4.65, "劈字弱·笔画相触": 4.7, "书级提示": 4.8, "已钉": 5}


STRUCT_ACTS = ("需钉子", "格号不符", "版式不符", "钉子未生效", "cv丢笔")
#: 无旗、只靠列级切错概率挑出的列（`seg_check.score_look`，缺省关）
SCORE_ACT = "分数·看图"
#: 分档阈值＝切错概率（1−col_score）；按文渊阁列表 col_wenyuange.json 的先验校准标定（见模块说明）
TIER_A_P = 0.30
TIER_B_P = 0.10
NONBODY_ACT = "非正文页（不处理）"


def col_scores(prod: Path | str, book: str, pages: set[int] | None = None) -> dict[tuple[int, int], float]:
    """{(页, 列): 本列切对的概率}：读 `<产物根>/<册>/cut_gate/p*.json` 里 `row_segment_gate_manifest.columns[].col_score`。
    没有 cut_gate 产物、或页上没落 col_score（没开列级判官、整列人钉）的列不在里头。"""
    out: dict[tuple[int, int], float] = {}
    d = Path(prod) / book / "cut_gate"
    if not d.is_dir():
        return out
    for f in sorted(d.glob("p*.json")):
        try:
            pg = int(f.stem[1:])
        except ValueError:
            continue
        if pages and pg not in pages:
            continue
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for c in ((doc.get("row_segment_gate_manifest") or {}).get("columns") or []):
            v = c.get("col_score")
            if isinstance(v, (int, float)) and c.get("col") is not None:
                out[(pg, int(c["col"]))] = float(v)
    return out


def tier_of(act: str, p_wrong: float | None) -> str:
    """分档：A 必处置（结构类处置或切错概率 ≥ TIER_A_P）、B 优先看（其余需看图处置或切错概率 ≥ TIER_B_P）、C 抽看（其余有旗的列）；非正文页、点名跳过页、卷首页「−」。"""
    if act in (NONBODY_ACT, "点名跳过", "卷首页"):
        return "−"
    if act in STRUCT_ACTS or (p_wrong is not None and p_wrong >= TIER_A_P):
        return "A"
    if act in LOOK or (p_wrong is not None and p_wrong >= TIER_B_P):
        return "B"
    return "C"


def apply_tiers(rows: list[dict], scores: dict[str, float], score_look: float | None = None,
                no_add: set[str] | frozenset = frozenset()) -> list[dict]:
    """给每行加「档」「切对概率」，并重排；`score_look` 给了就把无旗但切错概率 ≥ 它的列补成「分数·看图」行。
    `scores`＝{"册:页:列": 切对概率}；`no_add`＝不凭分数补行的列（卷首页、非正文页）。"""
    have = {r["列"] for r in rows}
    if score_look is not None:
        for key, sc in scores.items():
            if key in have or key in no_add or 1.0 - sc < score_look:
                continue
            rows.append({"列": key, "类": "结构", "处置": SCORE_ACT, "结构分": 0, "装饰分": 0, "各项": "{}",
                         "例格": f"列级切错概率 {1.0 - sc:.2f}（col_score {sc:.3f}）"})
    for r in rows:
        sc = scores.get(r["列"])
        r["切对概率"] = "" if sc is None else f"{sc:.3f}"
        r["档"] = tier_of(r["处置"], None if sc is None else 1.0 - sc)

    def key(r):
        sc = scores.get(r["列"])
        pw = -1.0 if sc is None else 1.0 - sc
        t = r["档"]
        base = (ORDER.get(r["处置"], 9), -r["结构分"], -r["装饰分"])
        return ("ABC−".index(t), base[0], -pw, *base[1:]) if t == "A" else ("ABC−".index(t), -pw, *base)
    rows.sort(key=key)
    return rows


def mark_nonbody(rows: list[dict], nonbody: set[tuple[str, int]]) -> int:
    """册配置 `page_kinds` 声明的非正文页（roster／table／cover）上的列：处置改「非正文页（不处理）」，不进需看图、不算结构列
    （Agent 12-15：汉书 32:120 职名页被 seg check 报需钉子；`seg gate` 早就按 page_kinds 不挡，seg check 自己却没认）。
    `nonbody`＝{(册, 页)}。只动处置为结构类／看图类、以及「公用清格」（只有装饰旗 Lh／Lv／FOR 等：表格页的表线、职名页的格线
    必然落进格框，是整页型误报，不再逐列标；Agent／GM1-B 12-16，新唐书 12 补声明 table 页）的行，改前的处置记进 `原处置` 字段。
    返回改了几列。"""
    n = 0
    for r in rows:
        if r["处置"] not in LOOK and r["处置"] != "公用清格":
            continue
        b, pg, _ = str(r["列"]).split(":")
        if (b.lstrip("0") or b, int(pg)) in nonbody or (b, int(pg)) in nonbody:
            r["原处置"] = r["处置"]
            r["处置"] = NONBODY_ACT
            n += 1
    return n


def page_suspects(rows: list[dict], min_cols: int = 3) -> list[tuple[str, int, int, list[str]]]:
    """整页型嫌疑：同一页有 ≥min_cols 列结构类处置（需钉子、格号不符、版式不符、钉子未生效、cv丢笔）。
    单列钉治不了的整页型问题（页型没声明、整页版框偏、列网错一列）会在这里扎堆；返回 [(册, 页, 列数, 列号…)]，列数多的在前。"""
    by: dict = collections.defaultdict(list)
    for r in rows:
        if r["处置"] in STRUCT_ACTS:
            b, pg, col = str(r["列"]).split(":")
            by[(b, int(pg))].append(col)
    out = [(b, pg, len(cols), sorted(cols, key=int)) for (b, pg), cols in by.items() if len(cols) >= min_cols]
    out.sort(key=lambda t: (-t[2], t[0], t[1]))
    return out


def read_nonbody_for(books: list[str], ws: Path | None) -> set[tuple[str, int]]:
    """读册 yaml 的 page_kinds（数据目录 books/<册>.yaml，再找工作区 books/）→ {(册, 页)}。读不到就空集。"""
    from .pending_stats import nonbody_of_yaml
    roots: list[Path] = []
    try:
        from ._cv import data_root
        if ws:
            roots.append(Path(data_root(ws) or ws) / "books")
    except Exception:  # noqa: BLE001
        pass
    if ws:
        roots.append(Path(ws) / "books")
    out: set[tuple[str, int]] = set()
    for b in books:
        for root in roots:
            hit = [f for f in (root / f"{b}.yaml", root / f"{b.zfill(2)}.yaml", root / f"{b.zfill(3)}.yaml") if f.exists()]
            if hit:
                try:
                    for pg in nonbody_of_yaml(hit[0].read_text(encoding="utf-8")):
                        out.add((b, int(pg)))
                except Exception:  # noqa: BLE001
                    pass
                break
    return out



# ── 书配置 ──────────────────────────────────────────────────────────────────

def parse_pages(s: str) -> set[int]:
    out: set[int] = set()
    for part in filter(None, (x.strip() for x in str(s or "").split(","))):
        a, _, b = part.partition("-")
        out |= set(range(int(a), int(b or a) + 1))
    return out


def parse_skip(s: str) -> dict[str, set[int]]:
    """`01:39-52,01:121,04:124` → {"01": {39…52, 121}, "04": {124}}。"""
    out: dict[str, set[int]] = collections.defaultdict(set)
    for part in filter(None, (x.strip() for x in (s or "").split(","))):
        v, _, pg = part.rpartition(":")
        if not v:
            raise ValueError(f"--skip 要写 册:页 或 册:起-止，给了 {part!r}")
        out[v] |= parse_pages(pg)
    return dict(out)


def book_config(ws: Path | None) -> dict:
    """工作区 `workspace.yaml` 的 `seg_check:`（没有就空）。"""
    if ws is None or not (Path(ws) / "workspace.yaml").exists():
        return {}
    import yaml
    d = yaml.safe_load((Path(ws) / "workspace.yaml").read_text(encoding="utf-8")) or {}
    return d.get("seg_check") or {}


#: 各书只当提示的 seg check 旗（书级口径，来自书性质 seg.hint_flags；工作区 workspace.yaml `seg_check.hint_flags` 写了就以它为准，
#: 写 [] 即全按结构算）。写本字距、笔画长短不匀，按刻本定的几何检查在写本上多是字形本来如此：
#: - 史記（文淵閣寫本）BLOCK 字块过高：SJ 11-14 r59 20/37/41/42 册新增约 170 列，抽 25 列看图全是长笔／笔画相触、0 真错；
#:   r59 之后人钉的 77 列里带 BLOCK 的 14 列都另有结构旗，只当提示不掉召回（A22 11-14）。殿本照旧算结构
#:   （ZM 11-13 vol06 147:3、vol07 133:7 靠它抓到、已钉）。
def book_hint_flags(ws: Path | None) -> tuple[str, ...]:
    """这本书只当提示的旗：workspace.yaml `seg_check.hint_flags` 优先，没写按 `BOOK_HINT_FLAGS`（认书用 workspace.yaml 的 id）。"""
    cfg = book_config(ws)
    if "hint_flags" in cfg:
        return tuple(str(f) for f in (cfg.get("hint_flags") or ()))
    if ws is None:
        return ()
    from .review import seg_defect as sd
    bid = sd.book_id_of(ws)
    try:
        from .book_policy import behavior
        return tuple(behavior(bid).get("seg.hint_flags") or ())      # 书性质 seg.hint_flags（原写死表 BOOK_HINT_FLAGS，GM3 12-28）
    except (OSError, ValueError):
        return ("BLOCK",) if bid == "988g3f0wsu" else ()               # 性质表读不到：保持改写前的行为


def _skip_for(book: str, skip: dict[str, set[int]]) -> set[int]:
    """册号写法宽松：`01`、`1`、`vol01` 都认。"""
    keys = {book, book.lstrip("vol"), book.lstrip("vol").lstrip("0") or "0"}
    out: set[int] = set()
    for k, v in skip.items():
        kk = str(k)
        if kk in keys or kk.lstrip("0") in keys or kk.zfill(2) in keys:
            out |= v
    return out


# ── 待审原因码 ───────────────────────────────────────────────────────────────

def seg_causes(products_dir: Path, book: str) -> dict[tuple[int, int], list[tuple[str, str, bool]]]:
    """{(页, 列): [(格号, 原因码, 本列有○)]}，只要切分／对位类原因码。产物没有 seed_admit 就空。"""
    from .review.causes import book_causes
    root = Path(products_dir) / book
    if not decide_dir(root).exists():
        return {}
    hits = {k: r for k, r in book_causes(products_dir, book).items() if r["cause"] in SEG_CAUSES}
    if not hits:
        return {}
    circ = set()   # 列里有○（evidence.symbol）的列：整理本不录○，整列对位会错开，A 码多由此来
    for f in sorted(decide_pages(root)):
        for col in layer_strict(json.loads(f.read_text(encoding="utf-8")))["columns"]:
            for c in col["chars"]:
                ev = c.get("evidence") or {}
                if ev.get("symbol") == "○" or c.get("char") == "○":
                    _v, p, cn, _s = c["id"].split(":")
                    circ.add((int(p), int(cn)))
    out: dict = collections.defaultdict(list)
    for k, r in hits.items():
        p, c, s = k.split(":")
        out[(int(p), int(c))].append((s, r["cause"], (int(p), int(c)) in circ))
    return dict(out)


# ── 按列汇总 ────────────────────────────────────────────────────────────────

def aggregate(book: str, rows: dict[str, list], pinned: set[tuple[int, int]], causes: dict, skip: set[int],
              head_pages: int = 0, hint_flags: tuple[str, ...] = (), noref_pages: set[int] | frozenset = frozenset(),
              clip_end_low: bool = False, clip_only_look: bool = True) -> list[dict]:
    """cv 筛查的各张表＋原因码 → 按列一行（列、类、处置、结构分、装饰分、各项、例格）。
    `hint_flags`：这本书只当提示的旗（书级口径，`book_hint_flags`），计数改记 `<旗>_HINT`、不算结构分。
    `clip_end_low`（`seg_check.clip_end_low`，缺省关）：末格 CLIP 且边线压墨为 0 的记 CLIP_LOW、只当提示（殿本 85 册 12 处末格 CLIP 看图全误报；
    真切笔在殿本多不穿墨、边线压墨门槛量过会掉召回，所以不删旗，只降档，CV0 12-02 定）。
    `clip_only_look`（缺省开，`seg_check.clip_only_look: false` 关）：只有 CLIP（无任何其他结构旗）的列处置改「单旗CLIP·看图」，不排进需钉子（汉书35 人核 7/7 好）。
    `noref_pages`：册配置声明没有逐列参校的页（`noref_pages`），这些页上只有 pair 的对位串错记 ALIGN_NOREF、只当提示。"""
    col: dict = collections.defaultdict(collections.Counter)
    ex: dict = collections.defaultdict(list)

    def mine(r):
        return r[0] == book and str(r[2]).lstrip("-").isdigit()

    for r in rows.get("cell_flags", []):
        if not mine(r):
            continue
        k = (int(r[1]), int(r[2]))
        slot = str(r[4]).split()[0] if r[4] else ""
        for f in filter(None, str(r[3]).split(",")):
            col[k][f] += 1
            ex[k].append(f"{slot}{f}")
    for r in rows.get("orphan", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            where = str(r[4]).split()[0]
            col[k]["ORPH_" + where] += 1
            ex[k].insert(0, f"漏切{where}{str(r[4]).split('bbox', 1)[-1].strip()}")
    for r in rows.get("erased", []):            # cv eval/seg_screen.erased_strokes：清界行把字笔当界行抹了（全唐文 R033）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["ERASE"] += 1
            ex[k].insert(0, f"清界行抹笔 {r[4]}")
    for r in rows.get("bbox_drop", []):         # cv eval/seg_screen.bbox_drop：字框收墨丢了偏旁、或整字判成半格（R038）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["DROP"] += 1
            ex[k].insert(0, f"{r[3]}字框外丢墨 {r[4]}")
    for r in rows.get("edge_ink", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["EDGE"] += 1
            ex[k].insert(0, f"端外墨 {r[4]}")
    for r in rows.get("cell_size", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            for kind in str(r[3]).split(","):
                col[k]["TALL" if kind == "tall" else "SHORT"] += 1
            ex[k].insert(0, f"格高离群 {r[4]}")
    for r in rows.get("char_tall", []):         # seg_premain TALL：cell_shrink 字块高 ≥ 本列正文字块中位 × 1.6（并格的字块比格高离群更早露头）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["CTALL"] += 1
            ex[k].insert(0, f"字块格高离群 {r[4]}")
    for r in rows.get("block_tall", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["BLOCK"] += 1
            ex[k].insert(0, f"字块过高×{r[3]} {r[4]}")
    for r in rows.get("page_pitch", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["PITCH"] += 1
            ex[k].insert(0, f"格高对整页 列×{r[3]} {r[4]}")
    for r in rows.get("half_width", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["HALF"] += 1
            ex[k].insert(0, f"夹注半格宽 {r[4]}")
    for r in rows.get("cut_through", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            weak = str(r[3]) == "弱"            # cv CUT_WEAK_MOVE：挪不到 1/3 格高，多是上下字笔画相触（SJ 11-14），只当提示
            col[k]["CUT_WEAK" if weak else "CUT"] += 1
            ex[k].insert(len(ex[k]) if weak else 0, f"劈字{r[3]!s} {str(r[4]).split('，')[0]}")
    for r in rows.get("seg_defect", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            fl = DEFECT_FLAG.get(str(r[3]), str(r[3]))
            if fl == "FRAME" and "重" in str(r[4]):
                fl = "FRAME_HEAVY"
            if clip_end_low and fl == "CLIP" and "边线压墨 0.00" in str(r[4]) and "端末" in str(r[4]):
                fl = "CLIP_LOW"
            col[k][fl] += 1
            ex[k].insert(0 if fl in ("MERGED", "CLIP") else len(ex[k]), f"{str(r[4]).split()[0]}{fl}")
    for r in rows.get("align_drift", []):       # cv eval/seg_screen.align_drift：对位串错·疑整列错位（R017）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            kinds = set(str(r[3]).split(","))
            whole_page = "page" in kinds     # 一页报出 ≥3 列：透印、版式、整页没对上，降成提示（SJ 11-14 抽看）
            noref = k[0] in noref_pages and "pair" in kinds and not kinds & {"split", "run"}   # 没有逐列参校，放行少就凑够 pair（全唐文 11-17）
            fl = "ALIGN_NOREF" if noref else "ALIGN_PAGE" if whole_page else "ALIGN"
            col[k][fl] += 1
            ex[k].insert(0 if fl == "ALIGN" else len(ex[k]), f"对位串错({r[3]}) {r[4]}")
    for r in rows.get("inner_gap", []):         # cv eval/seg_screen.inner_gap：字内落缝（史記 R002，11-14）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["GAP"] += 1
            ex[k].insert(0, f"字内落缝 {r[3]} {str(r[4]).split('，格态')[0]}")
    for r in rows.get("tail_frame", []):        # cv eval/seg_screen.tail_frame_short：末格只有版框线而整理本说有字，少分一格（三史 12-29）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["TAILF"] += 1
            ex[k].insert(0, f"末格框线少一格 {r[3]}")
    for r in rows.get("geo_ref_ok", []):        # cv eval/seg_screen：格高／半格宽离群、但参校字证实，降成提示（不算结构）
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["GEO_OK"] += 1
            ex[k].append(f"{r[4]}证实")
    for r in rows.get("edge_frame_only", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["FRAME_ONLY"] += 1
            ex[k].append(f"{r[3]}框条")
    for (p, c), lst in causes.items():
        for s, code, circle in lst:
            col[(p, c)]["○对位" if circle else code] += 1
            ex[(p, c)].append(f"{s}{code}{'○' if circle else ''}")
    for r in rows.get("pin_slots", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["PIN"] += 1
            ex[k].insert(0, "格号不符:" + str(r[4]))
    for r in rows.get("pin_stale", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["PIN_STALE"] += 1
            ex[k].insert(0, "钉子未生效（产物早于钉子，从 row_segment 重跑）")
    for r in rows.get("layout_slots", []):
        if mine(r):
            k = (int(r[1]), int(r[2]))
            col[k]["LAYOUT"] += 1
            ex[k].insert(0, str(r[4]))
    out = []
    for k in set(col) | set(pinned):
        cn = col[k]
        for f in hint_flags:
            if cn.get(f):
                cn[f + "_HINT"] = cn.pop(f)
        hinted = [f for f in hint_flags if cn.get(f + "_HINT")]
        cause_n = sum(cn[a] for a in SEG_CAUSES)
        struct = (cn["ORPH_mid"] * 5 + cn["JZW"] * 3 + cn["JZN"] * 3 + cn["JZFLAT"] * 3 + cn["TALL"] * 3 + cn["CTALL"] * 3 + cn["BLOCK"] * 3 + cn["SHORT"] * 2 + cn["ORPH_head"]
                  + cn["MERGED"] * 3 + cn["CLIP"] * 2 + cn["PITCH"] * 2 + cn["HALF"] * 2 + cn["CUT"] * 2
                  + cn["ORPH_tail"] + cn["EDGE"]
                  + cn["PIN"] * 10 + cause_n * 2
                  + cn["ALIGN"] * 3 + cn["GAP"] * 3 + cn["ERASE"] * 3 + cn["DROP"] * 3 + cn["TAILF"] * 5)
        cosm = sum(cn[f] for f in COSM_FLAGS)
        frame = sum(cn[f] for f in FRAME_FLAGS)
        pg = "点名跳过" if k[0] in skip else "卷首页" if k[0] <= head_pages else ""
        if cn["PIN_STALE"]:
            cls, act = "结构", "钉子未生效"
        elif cn["PIN"]:
            cls, act = "结构", "格号不符"
        elif cn["LAYOUT"] and not pg:
            cls, act = "结构", "版式不符"
        elif pg:
            cls, act = ("结构" if struct else "装饰" if cosm or frame else "提示" if cn["GEO_OK"] or cn["ALIGN_PAGE"] or cn["ALIGN_NOREF"]
                         or cn["CUT_WEAK"] or cn["CLIP_LOW"] or hinted else "对位"), pg
        elif cn["ERASE"] or cn["DROP"]:
            cls, act = "结构", "cv丢笔"
        elif struct and k in pinned:
            cls, act = "结构", "已钉·复核"
        elif clip_only_look and cn["CLIP"] and struct - cause_n * 2 - cn["CLIP"] * 2 <= 0:
            # 只带 CLIP（可带 FOR 等装饰旗）的列降档：汉书35 人核 7/7 好（Agent 12-16，CV2 同意只降档不删；CLIP＋任何几何类旗仍走需钉子）
            cls, act = "结构", "单旗CLIP·看图"
        elif struct - cause_n * 2 > 0:
            cls, act = "结构", "需钉子"
        elif struct:
            cls, act = "对位", "原因码·看图"
        elif cn["○对位"]:
            cls, act = "对位", "对位（○）"
        elif frame:
            cls, act = "结构", "带框线·看图"
        elif cosm:
            cls, act = "装饰", "公用清格"
        elif cn["GEO_OK"]:
            cls, act = "提示", "格高·参校证实"
        elif cn["ALIGN_PAGE"]:
            cls, act = "提示", "对位串错·整页"
        elif cn["ALIGN_NOREF"]:
            cls, act = "提示", "对位串错·无逐列参校"
        elif cn["CUT_WEAK"]:
            cls, act = "提示", "劈字弱·笔画相触"
        elif cn["CLIP_LOW"]:
            cls, act = "提示", "末格切笔·边线无墨"
        elif hinted:
            cls, act = "提示", "书级提示"
        elif k in pinned:
            cls, act = "", "已钉"
        else:
            continue
        out.append({"列": f"{book}:{k[0]}:{k[1]}", "类": cls, "处置": act, "结构分": struct, "装饰分": cosm + frame,
                    "各项": json.dumps(dict(cn), ensure_ascii=False), "例格": " ".join(ex[k][:14])})
    out.sort(key=lambda r: (ORDER.get(r["处置"], 9), -r["结构分"], -r["装饰分"]))
    return out


# ── 受影响页检测器（GUJI-792，批 D 定点重放；Agent 12-17 提）────────────────────────
#: 几何类旗：格高／格宽／字块／夹注半格宽类，与 CLIP（切笔，同字对照）区分；`aggregate` 里「CLIP＋任何几何类旗仍走需钉子」的「几何类」就是这批
GEOM_FLAGS = ("TALL", "CTALL", "SHORT", "PITCH", "HALF", "JZW", "JZN", "JZFLAT", "CUT", "BLOCK")
#: 检测器名 → 谓词（输入：列清单行的「各项」计数字典）。要加新检测器往这里加
AFFECTED_DETECTORS = {
    "clip_geom": lambda cn: bool(cn.get("CLIP")) and any(cn.get(f) for f in GEOM_FLAGS),
}


def _compress_pages(pages) -> list:
    """升序页号 → `[3, "10-14", 20]`（连续 ≥3 页写区间；同 cv scripts/affected_pages._compress）。"""
    ps = sorted(set(pages))
    out, i = [], 0
    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{ps[i]}-{ps[j]}")
        else:
            out.extend(ps[i:j + 1])
        i = j + 1
    return out


def affected_pages(allrows: list[dict], detectors=None) -> dict[str, dict[str, set[int]]]:
    """列清单行（`aggregate` 输出）→ {检测器: {册: {页}}}。**按列判、按页报**：该页任一列命中就报整页（超集，同 cv affected_pages）。
    不含点名跳过／卷首页／非正文页的列（处置是这些的列 `各项` 仍有旗，但这些页不重放，故排除）。"""
    dets = {k: AFFECTED_DETECTORS[k] for k in (detectors or AFFECTED_DETECTORS)}
    skip_acts = {"点名跳过", "卷首页", NONBODY_ACT}
    out: dict[str, dict[str, set[int]]] = {k: {} for k in dets}
    for r in allrows:
        if r.get("处置") in skip_acts:
            continue
        try:
            cn = json.loads(r.get("各项") or "{}")
            book, pg, _col = str(r["列"]).rsplit(":", 2)
            pg = int(pg)
        except (ValueError, KeyError):
            continue
        for name, pred in dets.items():
            if pred(cn):
                out[name].setdefault(book, set()).add(pg)
    return out


def affected_jsonl_lines(found: dict[str, dict[str, set[int]]], why: str = "seg check") -> list[str]:
    """`affected_pages` 的结果 → 页级开关表同格式的 jsonl 行（cv `core/page_switch.py`：{"book","step","pages","set","why"}）。
    step 固定 `seg_check`（不是流水线步骤，只表示由 seg check 检出）；`set` 写 `{"detector": 名}`，转页级开关时由用的人按修复项改写。"""
    lines = []
    for name, books in found.items():
        for b, pages in sorted(books.items()):
            if pages:
                lines.append(json.dumps({"book": b, "step": "seg_check", "pages": _compress_pages(pages),
                                         "set": {"detector": name}, "why": f"{name} 检测器 {why}"}, ensure_ascii=False))
    return lines


def montage(rows: list[dict], out: Path, limit: int = 60) -> int:
    """需看图的列：列图上画 cell_shrink 字框（红＝字、绿＝空），12 列一张。"""
    from PIL import Image, ImageDraw

    from ._cv import (
        ImageCache,
        ProductStore,
        RunContext,
        column_key,
        load_book,
        page_key,
        read_view,
    )
    from ._cv import steps as _s  # noqa: F401
    store, cache = ProductStore(), ImageCache()
    ctxs: dict = {}
    tiles = []
    for r in rows[:limit]:
        book, p, c = r["列"].rsplit(":", 2)
        p, c = int(p), int(c)
        if book not in ctxs:
            ctxs[book] = RunContext(load_book(book), store, cache, log=lambda _: None)
        try:
            img = ctxs[book].materialize("column_image", column_key(p, c))
        except Exception:  # noqa: BLE001
            continue
        ci = read_view(store, book, "cell_shrink", page_key(p), "char_index")   # 收尾选用的切法（备选列取备选那份）
        chars = [] if ci is None else [x for cc in ci.columns if cc.col == c for x in cc.chars if x.bbox_col]
        im = Image.open(img).convert("RGB")
        d = ImageDraw.Draw(im)
        for x in chars:
            a, b, e, f = x.bbox_col
            d.rectangle([a, b, e, f], outline=(255, 0, 0) if x.cell_type == "char" else (0, 160, 0), width=2)
            d.text((a + 2, b + 2), x.id.split(":")[3], fill=(0, 0, 255))
        d.text((2, 2), r["列"], fill=(0, 128, 0))
        im.thumbnail((180, 2000))
        tiles.append(im)
    for i in range(0, len(tiles), 12):
        ch = tiles[i:i + 12]
        sh = Image.new("RGB", (186 * len(ch), max(t.height for t in ch)), "white")
        for j, t in enumerate(ch):
            sh.paste(t, (j * 186, 0))
        sh.save(out / f"需看图_{i // 12 + 1}.png")
    return len(tiles)


# ── 召回尺子 ────────────────────────────────────────────────────────────────

def ruler_rows(books: list[str] | None = None) -> list[dict]:
    """中心库里人修过的列：{book, page, col, source, status, ts（第一次写的时间）}。退役（stale）的照列。"""
    from ._cv import verdict_store
    vs = verdict_store()
    out = []
    for src, shard in RULER_SHARDS.items():
        p = Path(vs.items_path(shard))
        if not p.exists():
            continue
        seen = set()
        for ln in p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            a = d.get("anchor") or {}
            if a.get("page") is None or a.get("col") is None or d.get("status") in ("rejected", "withdrawn"):
                continue                # 退役（stale）的也算：人当时确实修过这一列
            b = str(a.get("book"))
            if books and b not in books:
                continue
            k = (b, int(a["page"]), int(a["col"]), src)
            if k in seen:
                continue
            seen.add(k)
            hist = d.get("history") or []
            out.append({"book": b, "page": k[1], "col": k[2], "source": src, "status": d.get("status", "active"),
                        "ts": (hist[0].get("ts") if hist else "") or d.get("created_at", "")})
    out.sort(key=lambda r: (r["book"], r["page"], r["col"], r["source"]))
    return out


def _iso_to_epoch(ts: str) -> float | None:
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def page_run_ts(products_dir: Path, book: str) -> dict[int, float]:
    """row_segment 各页产物的生成时间（manifest 的 ts）。"""
    p = Path(products_dir) / book / "row_segment" / "_manifest.jsonl"
    out: dict[int, float] = {}
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                d = json.loads(ln)
                if d.get("ts") and str(d.get("key", "")).startswith("p"):
                    out[int(d["key"][1:])] = float(d["ts"])
    return out


def recall(ruler: list[dict], rows: dict[str, list], products_dir: Path, books: list[str],
           pages: set[int] | None, skip: dict[str, set[int]]) -> dict:
    """只量产物里错还在的人修列，看各检查、合起来各抓到几列。

    产物里错还在不在：manual-cells 看本页产物有没有用上钉子（`pin_stale` 表里的列＝没用上）；其余人裁看修的时间
    是否晚于本页 row_segment 产物的时间（manifest ts）。`pin_stale` 本身不算检查（它是拿钉子对的）。"""
    flagged: dict[str, set] = collections.defaultdict(set)
    for name, rs in rows.items():
        if name in ("pin_slots", "pin_stale", "geo_ref_ok"):     # geo_ref_ok 是按参校字豁免掉的，不算报出
            continue
        for r in rs:
            if str(r[2]).lstrip("-").isdigit():
                flagged[name].add((r[0], int(r[1]), int(r[2])))
            elif name in ("colnet_page", "layout_col_shift", "frame_margin", "gutter_ink"):
                flagged[name].add((r[0], int(r[1]), None))
    stale_pins = {(r[0], int(r[1]), int(r[2])) for r in rows.get("pin_stale", [])}
    run_ts = {b: page_run_ts(products_dir, b) for b in books}
    target, fixed = set(), set()
    for r in ruler:
        b, p, c = r["book"], int(r["page"]), int(r["col"])
        if b not in books or (pages and p not in pages) or p in _skip_for(b, skip):
            continue
        if r.get("source") == "manual-cells":
            (target if (b, p, c) in stale_pins else fixed).add((b, p, c))
            continue
        t, fix = run_ts.get(b, {}).get(p), _iso_to_epoch(r["ts"])
        if t is None or fix is None:
            continue
        (target if fix > t else fixed).add((b, p, c))
    fixed -= target
    target = sorted(target)

    def hit(k, name):
        return k in flagged[name] or (k[0], k[1], None) in flagged[name]
    per = {name: sum(hit(k, name) for k in target) for name in flagged}
    anyhit = {k for k in target if any(hit(k, n) for n in flagged)}
    return {"n": len(target), "already_fixed": len(fixed), "any": len(anyhit), "per_check": per,
            "missed": [f"{b}:{p}:{c}" for b, p, c in target if (b, p, c) not in anyhit]}


def defect_rows(books: list[str], pages: set[int] | None, skip: dict[str, set[int]], ws: Path | None,
                incomplete: list[str] | None = None) -> list[tuple]:
    """同字对照切坏检测（`review.seg_defect.book_flags`，有尺子：殿本列端 677 块，切笔查全 0.69／查准 0.84，
    带框 0.60／0.79）→ 筛查表行 (book, page, col, seg_kind, "格号 特征 程度")。书级阈值取 `SELFCHECK_BOOKS`
    （按工作区的 book-text id），没登记的书用殿本口径（查带框）。缺 seed_admit 等产物的册跳过并提示。"""
    from ._cv import ImageCache, ProductStore, cache_root, products_root
    from .review import seg_defect as sd
    store, cache = ProductStore(Path(products_root())), ImageCache(Path(cache_root()))
    bid = sd.book_id_of(ws) if ws else ""
    opts = sd.book_opts(bid) if bid else None
    if opts is None:
        opts = {"frame": True}
        print(f"⚠️ 同字对照切坏检测：认不出书（工作区 {ws or '未给'}，id {bid or '-'}）不在 SELFCHECK_BOOKS 里，按殿本口径跑"
              "（clip_edge_ink 0、查带框）；写本书这样会把长笔伸出格报成 CLIP，跑前给 -w <书仓>", file=sys.stderr)
    if ws and book_config(ws).get("clip_end_low"):
        opts = {**opts, "clip_end_tag": True}  # 只在开关开时给末端特征加「端末／端首」，关着 seg_defect 文字逐字不变
    out = []
    for b in books:
        pgs = [p for p in sd._pages_of(store, b) if (not pages or p in pages) and p not in _skip_for(b, skip)]
        try:
            rs, _meta = sd.book_flags(b, store, cache, opts, pages=pgs)
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ {b}：同字对照切坏检测没跑成（{type(e).__name__}: {e}），列清单里不含并格／切笔／带框", file=sys.stderr)
            if incomplete is not None:
                incomplete.append(f"{b}：同字对照切坏检测没跑成（{type(e).__name__}: {e}；缺 torch／权重／原图？）")
            continue
        for r in rs:
            parts = str(r["格号"]).split(":")
            if len(parts) < 4:
                continue
            out.append((b, int(parts[-3]), int(parts[-2]), r["seg_kind"],
                        f"{parts[-1]} {r['特征']} {r.get('程度') or ''}".strip()))
    return out


def job_text(report: str) -> str:
    """把 report.md 改排成任务单输出：逐列清单在前、○对位只留列数、计数与结论压最后。
    任务库只存每条命令输出的尾巴（runner `run_commands` 留末 6000 字），尾巴被截时丢的是清单头，不是计数。"""
    head, body, tail, n_dui, sec = [], [], [], 0, None
    for ln in report.splitlines():
        if ln.startswith("## "):
            sec = ln
            continue
        if not ln.strip() or ln.startswith("# "):
            continue
        if ln.startswith("结论："):
            tail.append(ln)
        elif sec is None:
            head.append(ln)
        elif sec.startswith("## ○"):
            n_dui += ln.startswith("- ") and ln != "- 无"
        else:
            body.append(ln)
    return "\n".join(body + [f"- ○对位（不归切分）{n_dui} 列，明细见 report.md"] + head + tail)


# ── 格几何（seg gate 用）────────────────────────────────────────────────────

def col_geometry(row_segment: dict, char_index=None) -> dict[int, str]:
    """一页 row_segment 产物（JSON）＋ cell_shrink char_index → {列: 格几何串}。

    串＝`格框#字框`：格框是按格号排的 `格号[a|b]:x0,y0,x1,y1`（row_segment 切出的格，夹注左右分界也在里头），字框同写法
    （cell_shrink 收墨后的框，cell_shrink 改了归墨也算切分变了）。都用整页坐标——列图原点会随 border_detect 挪，列图坐标不可比。
    seg gate 拿两个包同一列的串比（`seg_gate.geometry_same`）：格号集合一样、线和框都挪不到 `GEO_SAME_TOL` 格高，就算切分没变，
    seg check 报的差异只能来自对位、放行、参校本等下游（全唐文 R020，A22 11-14）。"""
    rows: dict[int, list] = collections.defaultdict(list)
    for cc in (row_segment.get("cells") or {}).get("columns") or []:
        for x in cc.get("cells") or []:
            qs = x.get("quad_page") or []
            if qs:
                xs, ys = [q[0] for q in qs], [q[1] for q in qs]
                rows[int(cc["col"])].append((int(x["slot"]), str(x.get("sub") or ""),
                                             round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))))
    boxes: dict[int, list] = collections.defaultdict(list)
    for cc in getattr(char_index, "columns", None) or []:
        for x in cc.chars:
            if x.bbox_page:
                boxes[int(cc.col)].append((int(x.slot), str(x.sub or ""), *(round(v) for v in x.bbox_page)))
    out = {}
    for c in rows:
        g = ";".join(f"{s}{sub}:{a},{b},{e},{f}" for s, sub, a, b, e, f in sorted(rows[c]))
        bx = ";".join(f"{s}{sub}:{a},{b},{e},{f}" for s, sub, a, b, e, f in sorted(boxes.get(c, [])))
        out[c] = f"{g}#{bx}"
    return out


def write_col_geometry(books: list[str], pages: set[int] | None, path: Path) -> int:
    """查过的页每列一行 (列, 格几何)，给 `guji seg gate` 判「格几何没变」。读不到 row_segment 的页跳过。"""
    from ._cv import ProductStore, page_key
    store = ProductStore()
    n = 0
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["列", "格几何"])
        for b in books:
            pgs = sorted(int(q.stem[1:]) for q in store.step_dir(b, "row_segment").glob("p*.json") if q.stem[1:].isdigit())
            for p in pgs:
                if pages and p not in pages:
                    continue
                try:
                    d = json.loads(store.path(b, "row_segment", page_key(p)).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                try:
                    ci = store.read(b, "cell_shrink", page_key(p), "char_index")
                except Exception:  # noqa: BLE001
                    ci = None
                for c, g in sorted(col_geometry(d, ci).items()):
                    w.writerow([f"{b}:{p}:{c}", g])
                    n += 1
    return n


# ── 一条命令 ────────────────────────────────────────────────────────────────

def _book_of(book: str):
    from ._cv import load_book
    return load_book(book)


def override_pins(book: str) -> set[tuple[int, int]]:
    """册配置 `row_segment.page_map_overrides`（corpus 下 jsonl，一行 `{"vol","page","col",字段…}`）里本册带 `cuts`
    或 `slots` 的行 → {(页, 列)}：人核过格线／格位的列，算钉子（`drop` 删列的不算）。没配、文件不在给空。"""
    from ._cv import corpus_path
    rel = ((_book_of(book).params or {}).get("row_segment") or {}).get("page_map_overrides") or ""
    p = Path(corpus_path(rel)) if rel else None
    if p is None or not p.exists():
        return set()
    out = set()
    for ln in p.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        if str(r.get("vol")) == book and not r.get("drop") and (r.get("cuts") or r.get("slots")):
            out.add((int(r["page"]), int(r["col"])))
    return out


def noref_pages(book: str, pages) -> set[int]:
    """`pages` 里册配置 `reference_profile` 声明为 text／none（没有逐列参校）的页；没声明的册给空。"""
    prof = getattr(_book_of(book), "reference_profile", None)
    if prof is None or not getattr(prof, "declared", False):
        return set()
    return {int(p) for p in pages if prof.kind_of(int(p)) in ("text", "none")}


#: row_segment 列级报错「弹性 DP 无解」：cv `row_segment.blank_column_grid`（cv #2252／#2253，11-30 缺省开）会把其中的空栏列改出空格网，
#: 但缺省开不让没写键的册过期——旧产物里的这些列不会自动重切。书层写 `row_segment.blank_column_grid: true` 才过期重切。
DP_FAIL = "弹性 DP 无解"


def dp_fail_cols(products_dir: Path, book: str, pages: set[int] | None = None) -> list[tuple[int, int]]:
    """本册 row_segment 产物里列级报「弹性 DP 无解」的 (页, 列)；没产物给空。"""
    d = Path(products_dir) / book / "row_segment"
    out = []
    for f in sorted(d.glob("p[0-9]*.json")) if d.is_dir() else ():
        try:
            pg = int(f.stem[1:])
        except ValueError:
            continue
        if pages and pg not in pages:
            continue
        cols = ((json.loads(f.read_text(encoding="utf-8")).get("cells") or {}).get("columns")) or []
        out += [(pg, int(c["col"])) for c in cols if DP_FAIL in str(c.get("error") or "")]
    return out


def blank_grid_on(book: str) -> bool:
    """册配置显式写了 `row_segment.blank_column_grid: true`（进指纹、会过期重切）。"""
    return ((_book_of(book).params or {}).get("row_segment") or {}).get("blank_column_grid") is True


def dp_fail_hint(book: str, cols: list[tuple[int, int]], on: bool) -> list[str]:
    """有 DP 无解列、书层没写 blank_column_grid: true → 提示行；否则空。"""
    if not cols or on:
        return []
    pgs = sorted({p for p, _ in cols})
    return [f"- ⚠️ 册 {book}：{len(cols)} 列「{DP_FAIL}」（页 {','.join(map(str, pgs[:20]))}{' …' if len(pgs) > 20 else ''}），"
            "书层没写 `row_segment.blank_column_grid: true`：空栏列的旧产物不会自动重切。是空栏页就写上它"
            "（或 page_kinds 标 cover）再从 row_segment `--force` 重跑；不是空栏的看图钉。"]


#: 夹注半格宽异常（JZN）：一格夹注两半（a 右／b 左）宽度比 min/max 低于它。全唐文 12-10：068:32:4「并序」两半 92／254px（0.36），
#: 右半被切成窄条、左半吃掉半个字，机器仍给高分；全 120 册 20240 对夹注里 <0.6 的 42 对（几何即可查，不要列图）。
JZN_RATIO = 0.6
#: 夹注当正文并成一格（JZFLAT）：cell_shrink 字块宽高比 ≥ 此值、宽 ≥ JZFLAT_MIN_W px、机器没放行（char_decide admit 假）。
#: 全唐文 12-10：「字闕」「二其」「一闕」「謝叔」两个小注字并在一个正文格里，被读成一个怪字（098 册 14:6:22 四其→畔）。
JZFLAT_ASPECT = 1.5
JZFLAT_MIN_W = 150
#: 宽扁但看得出是一个字的不报（2027-01-01，三史 406 格逐格看图：268 格是印章红点把单字的字块撑宽）：坐标对位给的整理本字就是定下的字，
#: 或字形库首位相似度 ≥ 此值——两个小字并出来的怪字最高只到 0.912（三國志 13:84:2:15），整字认得准的都在 0.93 以上。
JZFLAT_ONE_COV = 0.93
JZFLAT_EXEMPT = frozenset("王八玉入二三一士土工")  # 横画长的真单字，宽扁但不是并格


def _ref_conf(prod: Path, book: str, page: int) -> dict:
    """一页 {(列, 格号, sub): 参校字证实与否}（cv `seg_screen.ref_confirmed` 同一判据）；没有 align_ref／glyph_match 就空（不豁免）。
    换用备选切法的列不给（JZN 量的是主切法的格，备选列同号的格不是同一格，不能拿它的字证实）。"""
    import json
    from types import SimpleNamespace as NS

    from ._cv import ref_confirmed
    from .alt_cut import glyph_match_columns, page_alt_cols
    name = f"p{page:04d}.json"
    try:
        al = json.loads((Path(prod) / book / "align_ref" / name).read_text(encoding="utf-8"))["align_ref"]
        gm = json.loads((Path(prod) / book / "glyph_match" / name).read_text(encoding="utf-8"))["glyph_match"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    aref = NS(coord=[NS(id=r["id"], ref_char=r.get("ref_char")) for r in al.get("coord") or []])
    alt = set(page_alt_cols(Path(prod) / book, page))
    glyph = NS(columns=[NS(col=c["col"], chars=[NS(id=h["id"], slot=h["slot"], sub=h.get("sub"), candidates=h.get("candidates"))
                                               for h in c.get("chars") or []])
                        for c in glyph_match_columns(gm, Path(prod) / book, page) if c["col"] not in alt])
    return ref_confirmed(glyph, aref)


def _one_char_ids(prod: Path, book: str, page: int) -> tuple[dict, set]:
    """一页（{字格 id: 坐标对位的整理本字}，字形库首位 ≥ `JZFLAT_ONE_COV` 的字格 id）；产物缺哪份哪份就空（不豁免）。"""
    import json

    from .alt_cut import page_alt_cols
    name = f"p{page:04d}.json"

    def load(step: str) -> dict:
        try:
            return json.loads((Path(prod) / book / step / name).read_text(encoding="utf-8"))[step]
        except (OSError, ValueError, KeyError, TypeError):
            return {}
    alt = {str(c) for c in page_alt_cols(Path(prod) / book, page)}      # 换用备选切法的列：定的字不是主切法这一格的
    ref = {r["id"]: r.get("ref_char") for r in load("align_ref").get("coord") or [] if r["id"].split(":")[2] not in alt}
    sure = {h["id"] for c in load("glyph_match").get("columns") or [] for h in c.get("chars") or []
            if h.get("candidates") and float(h["candidates"][0][1]) >= JZFLAT_ONE_COV}
    return ref, sure


def jz_geo_rows(books: list[str], pages: set[int] | None, prod: Path, unchecked=None, ref_ok: list | None = None) -> list[tuple]:
    """只读产物（row_segment、cell_shrink、char_decide），**不要列图**：
    - JZN：夹注 a/b 两半宽度比 < `JZN_RATIO`；
    - JZFLAT：正文格字块又宽又扁且机器没放行，疑似夹注两字并成一格。
    行 (册, 页, 列, 旗, 说明)，说明首词是格号（同 cell_flags）。读不到的页**不再静默跳过**：记进 ``unchecked``（``unchecked.Unchecked``，不给就用进程内 GLOBAL），
    由调用方在报告里单列「未检」（GUJI-903）。

    JZN 的参校字证实（12-29，三史 SCADA 夹注未决）：两半的参校字都落在各自字形匹配前 3 名，是窄字挨宽字
    （十｜漢、曰｜攝），中缝没切错，不报（`seg_screen.ref_confirmed`；邻格有反证的不算在这一格头上）。豁免的记进 ``ref_ok``
    （行同 cv `geo_ref_ok`），报告里照样看得见。缝切进字里的（教｜便、欲｜畢）字形对不上参校字，照报。
    JZFLAT 同理：看得出是一个字的（`JZFLAT_ONE_COV`）不报，也记进 ``ref_ok``。"""
    import json

    from . import unchecked as _U
    U = unchecked if unchecked is not None else _U.GLOBAL
    rows = []
    for b in books:
        rsdir = Path(prod) / b / "row_segment"
        if not rsdir.is_dir():
            U.note("seg_check.JZN/JZFLAT", b, "没有 row_segment 产物目录")
            continue
        for f in sorted(rsdir.glob("p*.json")):
            try:
                page = int(f.stem[1:])
            except ValueError:
                continue
            if pages and page not in pages:
                continue
            try:
                cols = json.loads(f.read_text(encoding="utf-8"))["cells"]["columns"]
            except (OSError, ValueError, KeyError, TypeError) as e:
                U.note("seg_check.JZN/JZFLAT", f"{b} p{page}", f"row_segment 读不出（{type(e).__name__}）")
                continue
            cover_cols = {col["col"] for col in cols if "cover_tpl" in (col.get("flags") or [])}   # 卷首题列（cover_tpl_dp 一字一格）：字块被印章噪点连宽不是夹注并格，JZFLAT 不查
            conf = None                    # 本页有 JZN 才读 align_ref／glyph_match
            for col in cols:
                cw = {}
                shifted = any(str(x).startswith("layout_shift") for x in col.get("flags") or [])
                for k in col.get("cells", []):
                    if k.get("sub") in ("a", "b") and k.get("kind", "").startswith("jiazhu"):
                        cw.setdefault(k["slot"], {})[k["sub"]] = float(k["x1"]) - float(k["x0"])
                for slot, d in cw.items():
                    if len(d) == 2 and max(d.values()) > 0 and min(d.values()) / max(d.values()) < JZN_RATIO:
                        if conf is None:
                            conf = _ref_conf(prod, b, page)
                        # 只看这一格两半：半格宽问的是中缝切没切进字，两半都认得出就没切错；邻格对不对与它无关（2027-01-01，三史 17 列）
                        if conf and not shifted and all(conf.get((col["col"], int(slot), s_)) for s_ in "ab"):
                            if ref_ok is not None:
                                ref_ok.append((b, page, col["col"], "JZN", f"{slot}ab×{min(d.values()) / max(d.values()):.2f}"))
                            continue
                        rows.append((b, page, col["col"], "JZN", f"{slot} 夹注半格宽 a{d['a']:.0f}／b{d['b']:.0f}"))
            ci = Path(prod) / b / "cell_shrink" / f"p{page:04d}.json"
            # 定字层新旧目录名逐页并认（旧包如殿本 cv 0.7.x 只有旧名，放行与否要读它；12-28：殿本 21:225:1:2 整格装两个夹注字，因此整册 JZFLAT 命中 0）
            name = f"p{page:04d}.json"
            cd = next((f for f in decide_pages(prod, b) if f.name == name), None)
            if not ci.exists():
                U.note("seg_check.JZFLAT", f"{b} p{page}", "没有 cell_shrink 产物")
                continue
            if cd is None:
                U.note("seg_check.JZFLAT", f"{b} p{page}", "没有 char_decide／seed_admit（放行与否读不到，宽扁字块无法判）")
            try:
                cs = json.loads(ci.read_text(encoding="utf-8"))["char_index"]["columns"]
                adm = {}
                if cd is not None:
                    cdj = json.loads(cd.read_text(encoding="utf-8"))
                    for c2 in (cdj.get("char_decide") or cdj.get("seed_admit"))["columns"]:
                        for ch in c2.get("chars", []):
                            adm[(c2["col"], ch.get("slot"), ch.get("sub"))] = ch
            except (OSError, ValueError, KeyError, TypeError) as e:
                U.note("seg_check.JZFLAT", f"{b} p{page}", f"cell_shrink／char_decide 读不出（{type(e).__name__}）")
                continue
            one = None                     # 本页有 JZFLAT 才读 align_ref／glyph_match
            for c2 in cs:
                if c2["col"] in cover_cols:
                    continue
                for ch in c2.get("chars", []):
                    if ch.get("cell_type", "char") != "char" or ch.get("sub"):
                        continue
                    x0, y0, x1, y1 = ch["bbox_col"]
                    w, h = x1 - x0, y1 - y0
                    if h <= 0 or w < JZFLAT_MIN_W or w / h < JZFLAT_ASPECT:
                        continue
                    d = adm.get((c2["col"], ch.get("slot"), ch.get("sub")))
                    if d is None or d.get("admit"):
                        continue
                    if (d.get("char") or "") in JZFLAT_EXEMPT:
                        continue
                    if one is None:
                        one = _one_char_ids(prod, b, page)
                    if ch.get("id") in one[1] or (d.get("char") and one[0].get(ch.get("id")) == d["char"]):
                        if ref_ok is not None:
                            ref_ok.append((b, page, c2["col"], "JZFLAT", f"{ch.get('slot')}×{w / h:.2f}"))
                        continue
                    rows.append((b, page, c2["col"], "JZFLAT", f"{ch.get('slot')} 字块 {w:.0f}×{h:.0f} 宽扁未放行，疑夹注两字并格"))
    return rows


#: CTALL 的「窄切候选对上参校字」：候选首位就是参校字、相似度 ≥ 前值；候选块高在本格格高的 中值 倍以上（不到的是把两字并格切掉了一个字，
#: 漢書 52:172:1「人出」）；候选块高与格高都 < 末值 × 本列字块中位
TALL_VARIANT = (0.96, 0.75, 1.6)


def _tall_variant_ok(prod: Path, book: str, page: int, col: int, slot: int, med: float) -> bool:
    """字块过高只是默认字块越过下面的格线、多吃了邻字的头（常｜員、幸｜雍），格线没错：同一格另有沿墨缝收窄的候选，
    首位就是参校字。认字、定字用的是对得上的那个候选，不算切错。"""
    import json
    cov_min, h_min, tall = TALL_VARIANT
    name = f"p{page:04d}.json"

    def col_of(step: str, key: str, items: str) -> list[dict]:
        cols = json.loads((Path(prod) / book / step / name).read_text(encoding="utf-8"))[key]["columns"]
        return [h for c in cols if c["col"] == col for h in c.get(items) or [] if h.get("slot") == slot]
    try:
        cells = col_of("row_segment", "cells", "cells")
        shr = col_of("cell_shrink", "char_index", "chars")
        gm = col_of("glyph_match", "glyph_match", "chars")
        al = json.loads((Path(prod) / book / "align_ref" / name).read_text(encoding="utf-8"))["align_ref"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if len(cells) != 1 or len(shr) != 1 or len(gm) != 1 or med <= 0:
        return False
    ref = next((r.get("ref_char") for r in al.get("coord") or [] if r["id"] == gm[0]["id"]), None)
    h_cell = cells[0]["y1"] - cells[0]["y0"]
    if not ref or h_cell >= tall * med:
        return False
    box = {v["cand_idx"]: v["bbox_col"] for v in shr[0].get("cand_variants") or [] if v.get("bbox_col")}
    for v in gm[0].get("cand_variants") or []:
        top = (v.get("candidates") or [None])[0]
        if top and top[0] == ref and top[1] >= cov_min and v["cand_idx"] in box:
            h = box[v["cand_idx"]][3] - box[v["cand_idx"]][1]
            if h_min * h_cell <= h < tall * med:
                return True
    return False


def char_tall_rows(books: list[str], pages: set[int] | None, prod: Path, ref_ok: list | None = None) -> list[tuple]:
    """premain 的 TALL（字块高 ≥ 本列字块中位 × `seg_premain.TALL_RATIO`）并进 seg check：行 (册, 页, 列, 'tall', 说明)。
    cv 的 `cell_size` 只看 row_segment 的格高（≥ 1.7×），格框本身没并、字块并了两字（脉经 2 册 69:5「發熱」「小堅」，格高只有 1.5×）就漏；
    premain 看 cell_shrink 字块高，所以能抓到。读不到 cell_shrink 的册（没跑到第三步的包）跳过。

    给了 ``ref_ok`` 就按参校字豁免（12-29，三史 SCADA 字块格高离群，与 cv 的 block_tall 同一判据 `seg_screen.ref_ok_cell`）：参校字落在
    该格字形匹配前 3 名、上下邻格无反证，是高字挨着扁字（萬｜一、準｜七），不是并格，不报、记进 ``ref_ok``。三史 103 册 343 格里 150 格
    证实，看图 36 格 35 格没切错（剩 1 格在末格框线列，由 tail_frame 报）；没证实的多是真并格（太守、欲出），照报。
    默认字块吃进邻字的头、但同格的窄切候选对得上参校字的也不报（`_tall_variant_ok`，2027-01-01）。premain 的闸不豁免。"""
    import re

    from . import seg_premain
    from ._cv import ref_ok_cell
    rows = []
    for b in books:
        conf: dict[int, dict] = {}
        for r in seg_premain.run([b], prod, set(), pages):
            if r[3] != "TALL":
                continue
            m = re.match(r"格(\d+) ", str(r[4]))
            if ref_ok is not None and m:
                pg = int(r[1])
                if pg not in conf:
                    conf[pg] = _ref_conf(prod, b, pg)
                mm = re.search(r"中位 (\d+)", str(r[4]))
                if conf[pg] and (ref_ok_cell(conf[pg], int(r[2]), int(m.group(1)), "")
                                 or mm and _tall_variant_ok(prod, b, pg, int(r[2]), int(m.group(1)), float(mm.group(1)))):
                    ref_ok.append((b, pg, int(r[2]), "CTALL", str(r[4]).replace(" 高", "高", 1)))
                    continue
            rows.append((r[0], r[1], r[2], "tall", r[4]))
    return rows


def run(books: list[str], out: Path, *, pages: set[int] | None = None, skip: dict[str, set[int]] | None = None,
        head_pages: int = 0, cell_checks: bool = True, causes: bool = True, montage_limit: int = 60,
        ruler_tsv: Path | None = None, defect: bool = True, ws: Path | None = None,
        allow_no_image: bool = False, allow_incomplete: bool = False) -> tuple[str, int]:
    from ._cv import products_root
    try:
        from ._cv import screen_seg_book, write_seg_screen_report
    except (ImportError, AttributeError) as e:
        raise SystemExit(f"❌ 装的 cv 没有 eval/seg_screen_run（cv #1447，2026-11-12 起的 dev）：先升级 cv（{e}）")
    skip = skip or {}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows: dict[str, list] = {}
    counts: dict = {}
    pinned_all: dict[str, set] = {}
    noref_all: dict[str, set] = {}
    prod = Path(products_root())
    for b in books:
        screen_seg_book(b, pages, False, rows, counts, cell_checks=cell_checks)
        from ._cv import resolved_manual_cells
        try:
            pinned_all[b] = {(int(p), int(c)) for p, c in resolved_manual_cells(b)}
        except Exception:  # noqa: BLE001
            pinned_all[b] = set()
        try:
            pinned_all[b] |= override_pins(b)
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ {b}：读覆盖行钉子没成（{type(e).__name__}: {e}），只认 manual-cells", file=sys.stderr)
        try:
            noref_all[b] = noref_pages(b, {int(r[1]) for r in rows.get("align_drift", []) if r[0] == b})
        except Exception:  # noqa: BLE001
            noref_all[b] = set()
    if cell_checks:
        rows["char_tall"] = char_tall_rows(books, pages, prod, ref_ok=rows.setdefault("geo_ref_ok", []))
        from . import unchecked as _U
        _u0 = len(_U.GLOBAL)
        rows.setdefault("cell_flags", []).extend(jz_geo_rows(books, pages, prod, ref_ok=rows.setdefault("geo_ref_ok", [])))
        if len(_U.GLOBAL) > _u0:                  # 缺输入不再静默当通过：单独报「未检」（GUJI-903）
            print("⚠ " + "\n  ".join(_U.GLOBAL.lines()), file=sys.stderr)
    for b in books:
        n_noimg = int((counts.get(b) or {}).get("no_column_image", 0))
        if n_noimg:
            print(f"⚠️ {b}：{n_noimg} 列没有列图——半格宽 HALF、格高离群、劈字、漏切块等看图类检查整列被跳过，结论不完整；"
                  f"先 `guji source pull {b}` 拉原图再跑（全唐文 12-10 因此漏查 068:32:4「并序」窄夹注）", file=sys.stderr)
    from .retired_env import reject as _reject_env
    _reject_env("GUJI_SEG_ALLOW_NO_IMAGE", "命令行 --allow-no-image")
    _reject_env("GUJI_SEG_ALLOW_INCOMPLETE", "命令行 --allow-incomplete")
    no_img = [b for b in books if int((counts.get(b) or {}).get("no_column_image", 0))]
    if no_img and cell_checks and not (allow_no_image):
        # 12-10 T29（QTW 随机看图报告）：没拉原图时看图类检查整列静默跳过、结论像「没问题」；改成拒跑，要越过显式给 --allow-no-image
        raise SystemExit(f"❌ {'、'.join(no_img)}：有列没有列图，看图类检查（半格宽、格高离群、劈字、漏切块）会被整列跳过，结论不完整；"
                         f"先 `guji source pull {no_img[0]}` 拉原图再跑（确要越过：--allow-no-image）")
    incomplete: list[str] = []
    for b in books:
        if cell_checks and (counts.get(b) or {}).get("cut_through_off"):
            incomplete.append(f"{b}：cut_through（格线劈字）没跑——缺 U-Net 归属裁判（torch／权重）")
        if (counts.get(b) or {}).get("layout_prior_missing"):
            incomplete.append(f"{b}：册配置点了格位表（layout_prior）但读不到，版式对格号／格位回退整项没查")
        if (counts.get(b) or {}).get("pins_read_failed"):
            incomplete.append(f"{b}：读 manual-cells 失败，钉子列被当普通列查")
    if defect:
        rows["seg_defect"] = defect_rows(books, pages, skip, ws, incomplete)
    if incomplete:
        if not (allow_incomplete):
            # 待办 #11：检查没跑成时结论会像「0 需处理」；缺件（torch／权重／原图）一律报错，不静默放过
            raise SystemExit("❌ seg check 有检查没跑成，结论不完整：\n  " + "\n  ".join(incomplete)
                             + "\n补齐环境（torch、cv 权重、guji source pull <册>）再跑；确要越过：--allow-incomplete")
    write_seg_screen_report(rows, counts, out / "筛查")
    allrows = []
    hint = book_hint_flags(ws)
    if hint:
        print(f"ℹ️ 本书只当提示的旗（书级口径）：{', '.join(hint)}", file=sys.stderr)
    for b in books:
        cz = seg_causes(prod, b) if causes else {}
        if pages:
            cz = {k: v for k, v in cz.items() if k[0] in pages}
        stale = {(int(r[1]), int(r[2])) for r in rows.get("pin_stale", []) if r[0] == b}
        pinned = {k for k in pinned_all[b] if (not pages or k[0] in pages) and k not in stale}
        allrows += aggregate(b, rows, pinned, cz, _skip_for(b, skip), head_pages, hint, noref_all.get(b, set()),
                             clip_end_low=bool(book_config(ws).get("clip_end_low")),
                             clip_only_look=book_config(ws).get("clip_only_look", True) is not False)
    nonbody = read_nonbody_for(books, ws)
    n_nb = mark_nonbody(allrows, nonbody)
    scores: dict[str, float] = {}
    no_add: set[str] = set()          # 点名跳过页、卷首页、非正文页上无旗的列不凭分数补行
    for b in books:
        sk = _skip_for(b, skip)
        for (pg, c), v in col_scores(prod, b, pages).items():
            if pg in sk:
                continue
            scores[f"{b}:{pg}:{c}"] = v
            if pg <= head_pages or (b, pg) in nonbody:
                no_add.add(f"{b}:{pg}:{c}")
    score_look = book_config(ws).get("score_look")
    allrows = apply_tiers(allrows, scores, float(score_look) if score_look not in (None, False, "") else None, no_add=no_add)
    fields = ["列", "类", "处置", "档", "切对概率", "结构分", "装饰分", "各项", "例格"]
    with open(out / "列清单.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(allrows)
    write_col_geometry(books, pages, out / "格几何.tsv")
    found = affected_pages(allrows)
    (out / "受影响页.jsonl").write_text("\n".join(affected_jsonl_lines(found)) + ("\n" if any(v for d in found.values() for v in d.values()) else ""), encoding="utf-8")
    look = [r for r in allrows if r["处置"] in LOOK]
    n_img = montage(look, out, montage_limit) if look else 0
    cnt = collections.Counter(r["处置"] for r in allrows)
    flags = collections.Counter(f for r in rows.get("cell_flags", []) for f in str(r[3]).split(",") if f)
    flags.update(DEFECT_FLAG.get(str(r[3]), str(r[3])) + ("重" if "重" in str(r[4]) else "")
                 for r in rows.get("seg_defect", []))
    same = sum(c.get("layout_same_count", 0) for c in counts.values())
    lines = [f"# 切分核查 {','.join(books)}", "",
             f"- 产物根 `{prod}`；页 {'全部' if not pages else ','.join(map(str, sorted(pages)))}",
             "- 处置计数（按列）：" + ("，".join(f"{k} {v}" for k, v in cnt.most_common()) or "无"),
             "- 逐格 flags：" + ("，".join(f"{k} {v}" for k, v in flags.most_common()) or "无"),
             f"- 版式格数同、编号不同（判过）：{same} 列",
             "- 受影响页（`受影响页.jsonl`，页级开关表格式）：" + ("，".join(f"{n} {sum(len(p) for p in d.values())} 页" for n, d in found.items()) or "无"),
             f"- 需看图列缩略图 {n_img} 列：`需看图_*.png`；各项检查原表在 `筛查/`", ""]
    if ruler_tsv:
        rl = list(csv.DictReader(open(ruler_tsv, encoding="utf-8"), delimiter="\t"))
        for r in rl:
            r["page"], r["col"] = int(r["page"]), int(r["col"])
        rc = recall(rl, rows, prod, books, pages, skip)
        (out / "召回.json").write_text(json.dumps(rc, ensure_ascii=False, indent=1), encoding="utf-8")
        pct = f"{rc['any'] / rc['n']:.0%}" if rc["n"] else "—"
        lines += ["## 召回（人修过、修在产物之后的列）", "",
                  f"- 量了 {rc['n']} 列（另 {rc['already_fixed']} 列产物已带上人修，不量）；任一检查抓到 {rc['any']} 列（{pct}）",
                  "- 各检查：" + ("，".join(f"{k} {v}" for k, v in sorted(rc["per_check"].items(), key=lambda t: -t[1]) if v)
                                 or "无"),
                  f"- 漏掉的列：{' '.join(rc['missed'][:40]) or '无'}", ""]
    if n_nb:
        lines += [f"- 非正文页（册配置 page_kinds 声明 roster／table／cover）上的 {n_nb} 列不处理（处置「{NONBODY_ACT}」）", ""]
    sus = page_suspects(allrows)
    if sus:
        (out / "整页型嫌疑.tsv").write_text("册\t页\t结构列数\t列\n" + "".join(
            f"{b}\t{pg}\t{n}\t{','.join(cols)}\n" for b, pg, n, cols in sus), encoding="utf-8")
        lines += ["## 整页型嫌疑（同页 ≥3 列结构类处置；单列钉治不了，先查页型声明、整页版框、列网，见 `整页型嫌疑.tsv`）", ""]
        lines += [f"- {b}:{pg}：{n} 列（{','.join(cols[:12])}{'…' if len(cols) > 12 else ''}）" for b, pg, n, cols in sus[:40]]
        lines += [""]
    lines += ["## 钉子未生效／格号不符／版式不符／需钉子／已钉复核／原因码看图", ""]
    lines += [f"- {r['列']} {r['处置']}：{r['例格']}" for r in look] or ["- 无"]
    dp_lines = []
    for b in books:
        try:
            dp_lines += dp_fail_hint(b, dp_fail_cols(prod, b, pages), blank_grid_on(b))
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ {b}：查 DP 无解列没成（{type(e).__name__}: {e}）", file=sys.stderr)
    if dp_lines:
        lines += ["", "## 弹性 DP 无解（空栏列）", ""] + dp_lines
    lines += ["", "## ○对位（不归切分，交对位／参校）", ""]
    lines += [f"- {r['列']}：{r['例格']}" for r in allrows if r["处置"] == "对位（○）"] or ["- 无"]
    bad = sum(1 for r in look if r["处置"] in ("钉子未生效", "格号不符", "版式不符", "需钉子"))
    lines += ["", f"结论：{'有 %d 列要处理（钉子未生效、格号不符、版式不符或需钉子）' % bad if bad else '0 钉子未生效、0 格号不符、0 版式不符、0 需钉子'}"]
    text = "\n".join(lines) + "\n"
    (out / "report.md").write_text(text, encoding="utf-8")
    return text, (3 if bad else 0)
