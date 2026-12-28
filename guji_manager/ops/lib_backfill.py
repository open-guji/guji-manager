"""放行格回库：机器已放行、库里却没有刻例（或不足）的字，核验后补进本书字形库（2026-11-17，Sheldon 定）。

## 为什么

机器放行的格本来不进字形库：持续进库的只有人裁（`guji db sync` 顺带落库，`feedback/auto_admit.py`），
机器来路的刻例全靠人手跑批（cv `scripts/book_lib_auto.py`）。全唐文 11-08 之后没人再跑，结果 120 册里
`rare_ref`／`witness3` 放行了 6.2 万格的 3859 个字，库里一例都没有：5a 相似度模型认不出这些字，只能认成
共用部件的别的字（樹认成榭、鄲认成鄆），每册都要靠第 7 步纠回来。七册实测 198 个 5a 自信错里 173 个是这个原因。

## 做什么（2026-11-18 规矩重定：确定了的格都是候选，每字最多 20 例，挑有区别的，来路分档）

对一册（或几册）`seed_admit` 已放行的格：

1. **选格**（`select`）：乙档通道（`match_ref`、`rare_ref`，两路独立证据）的格，库里该字不足 `cap`（20）例就是候选；
   丙档通道（`witness3`、`ref_lib` 等，整理本为主）只补不足 `thin`（3）例的字；文意通道和只有库自己作证的通道不选。
   `match_ref` 的格放行字领先别的候选字不到 `match_ref_gap` 的不选；己已巳、日曰 不选；该格已在库、已有人裁、曾被撤过库的不选。
2. **核验**（`Verifier.check`）：取管线自己的字块（`char_patch`），按入库同一把二值化和归一，得到**库里实际会存的那张图**，
   过字体模型（十万字模板）：模板首位必须就是放行字，墨量 >`INK_MIN`。不过的不进库，只记进报告。
   这一条是为了不重蹈 11-11 至 11-13「看图加厚」批的错（凭「看着与参校本同形」入库，分不开形近字，占库 13% 却占查实错标的 75%），
   也是「按刻形走」：整理本写郎、刻的是郞，模板首位落在郞上，这格不进。
3. **挑有区别的例**（`pick_diverse`）：用 5a 跨书通用底座的向量，与这个字已有某例相似度 ≥`dup_sim` 的算重复不进；
   每次挑离已有例最远的；同一个字每册最多进 `per_book`（2）例；已有 ≥`thin` 例而与已有例都不像（<`far_sim`）的算离群，不进、记进报告。
4. **抢首位核验**（2026-11-18，史記 r80，缺省关）：这一册的候选整批模拟进库（`ops/backfill_probe.BackfillProbe.steal_check`，原 cv #1679），
   库首位被新字抢走（harm）、又没有格被它救回（help）的字整字不进，记 `near_common`。
5. **入库**（`admit`）：`GlyphDB.admit_instance(provenance="auto")`，同时追加一条 `confirm` 事件
   （`actor=model`、`payload.source="auto"`、`backfill: true`，不算人裁，不进绑定表），证据里带通道、档、批次和
   核验结果，可按批次整批撤回（cv `scripts/book_lib_auto.py --withdraw <批次>`）。之后人裁同一格，以人裁为准。
   事件可重放（`feedback/consumers.py::_admit_backfills`）。

一次性补历史册：各册 `run(..., pool=…)` 只选格核验、存候选（可并行），再 `run_pools` 合起来统一挑、入库。

## 怎么触发

- 自动（缺省开，`workspace.yaml` 写 `glyph_lib.auto_backfill: false` 关）：`guji pipeline` 整册跑完没有失败页就对这一册跑一遍
  （`hooks.finished`；`GUJI_AUTO_BACKFILL=0` 临时关）。只改本机的库，随下一次 `guji db sync` 推上去。
- 手动：`guji glyph-db backfill --books 001,002 [--apply]`（不加 `--apply` 只报告）。

用法、数字与边界见 `wiki/自动化流程/放行格回库.md`。
"""
from __future__ import annotations
from ..products_io import DECIDE_STEPS
from ..products_io import decide_pages, is_decide_step
from ..products_io import RULING_STEP
from ..seg_flags import seg_flags  # noqa: F401  （原在本模块，搬到 seg_flags.py 避免 consumers 反向依赖 ops 成环）


from ..variant_pool import has_variant_partner  # noqa: F401  （叶子模块：consumers 也用，放这里会成环）

import collections
import datetime
import json
import os
import re
from contextlib import closing
import sqlite3
from pathlib import Path

# 来路分档（2026-11-18，Sheldon 定「确定了的格都该入库，每字上限 20，挑有区别的」；依据见文档第九节）：
# 乙档＝两路独立证据的通道，过核验就进，补到 `cap`；丙档＝整理本为主、库证据弱的通道，只补不足 `thin` 例的字；
# 其余通道（文意通道 context／group_flow／iron…、只有库自己作证的 match_solo／book_knn／near_knn／consensus_lib…）不自动进。
TIER_B = ("match_ref", "rare_ref")
TIER_C = ("witness3", "ref_lib", "match_replace", "match_margin", "coord_fallback")
CHANNELS = TIER_B + TIER_C
# 参校字进刻例收紧（CV0 12-24 18:48Z，CV4 18:51Z 定判据）：参校稿写「為」、图是「爲」，按「為」入库后库自己支持自己。
# 放行字有登记异体伴字（cv `seed_admit_pick.variant_partners`＝`is_variant_pair` 同一判法）、没有人裁，且放行字＝整理本字
# （按证据判，不看通道名：对位／坐标／备用本都算参校；`rare_ref` 不豁免）→ 不入刻例，进「待核池」（只记在报告 variant_ref_pool 和
# stat，不进字形库＝不参与库首位），等人裁或字图自证再升格。对所有书生效。`REF_ONLY_CHANNELS` 是兜底：这三个通道本来就站在参校上。
# 跳过名单只收书层有明文的归一字对：由书性质 char.fold_skip 推出（全唐文 巿→市、殿本 刋→刊；脉经 吴/吳 没有这条口径，不列；增减书线自己改性质值）。
REF_ONLY_CHANNELS = ("match_ref", "match_replace", "rare_ref")


# 书线看图结果（CV0 20:09Z，数据表不写死在代码里）：`config/variant_pair_review.tsv`，列：书(id)、字、伴字、结论、看图人、日期。
# 结论：「通过」＝看过没见到另一形，该对照常入库；「进池」＝见到另一形，该对在本书整对进池（凡放行字是这个字、不论伴字，一律不入刻例）。
# 记旗（伴字库里和整理本全文都没有）的字对照常入库、只出旗单（CV0 20:24Z：看图抽样不再是合并条件）；`FLAG_REVIEW_MIN`（5）只管旗单收哪些对。
# 数据表现在只记「进池」（书线、用户点选或换包发现另一形就加）。
FLAG_REVIEW_MIN = 5
VARIANT_REVIEW_TSV = Path(__file__).resolve().parent.parent / "config" / "variant_pair_review.tsv"


def load_pair_review(book_id: str | None = None, path: Path | None = None) -> dict:
    """{(字, 伴字): 结论}；只取本书（书 id 列＝`book_id`）。表缺失／读不了返回空（不拦）。"""
    out: dict = {}
    try:
        for ln in (path or VARIANT_REVIEW_TSV).read_text(encoding="utf-8").splitlines()[1:]:
            c = ln.split("\t")
            if len(c) >= 4 and c[0] == book_id:
                out[(c[1], c[2])] = c[3]
    except OSError:
        pass
    return out


def _book_pair_review() -> dict:
    try:
        from .._cv import workspace_root
        from ..review.seg_defect import book_id_of
        return load_pair_review(book_id_of(workspace_root()))
    except Exception:      # noqa: BLE001
        return {}


def _book_fold_chars() -> frozenset:
    try:
        from .._cv import workspace_root
        from ..review.seg_defect import book_id_of
        from .. import book_policy
        return frozenset(book_policy.behavior(book_id_of(workspace_root()))["lib_backfill.fold_chars"] or "")
    except Exception:      # noqa: BLE001 —— 没有工作区（单测）：不跳过任何字对
        return frozenset()


def book_text_chars(book_id: str, book_text: str | Path | None = None) -> frozenset:
    """本书整理本**全文**里出现过的字（book-text 仓 `Book/<id 倒数三位>/<id>/default/*.char.json` 的 cells.c）。
    CV4 12-24：只数现行包 align_ref 会漏（脉经 陰 全书 11 处、册1 2 处，包里对不上格的就读不到），所以真对手判定以全文为准。
    仓位置：参数 → 环境变量 `GUJI_BOOK_TEXT_DIR` → `~/open-guji/book-text`；找不到返回空集（再用 `book_ref_chars` 兜底）。"""
    root = Path(book_text or os.environ.get("GUJI_BOOK_TEXT_DIR") or Path.home() / "open-guji" / "book-text")
    d = root / "Book" / book_id[-3] / book_id[-2] / book_id[-1] / book_id / "default"
    out: set = set()

    def walk(o):
        if isinstance(o, dict):
            c = o.get("c")
            if isinstance(c, str):
                out.update(c)
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    try:
        for f in sorted(d.glob("*.char.json")):
            walk(json.loads(f.read_text(encoding="utf-8")).get("pages") or [])
    except Exception:      # noqa: BLE001
        return frozenset()
    return frozenset(out)


def _book_text_chars_here() -> frozenset:
    try:
        from .._cv import workspace_root
        from ..review.seg_defect import book_id_of
        return book_text_chars(book_id_of(workspace_root()))
    except Exception:      # noqa: BLE001
        return frozenset()


def book_ref_chars(root: Path, book: str) -> frozenset:
    """本书（现行产物里有的页）整理本里出现过的字：各页 align_ref 按 `cand_gate.read_ref_page` 同一读法。读不到的页略过。"""
    out: set = set()
    try:
        from ..cand_gate import read_ref_page
        for f in sorted((Path(root) / book / "align_ref").glob("p*.json")):
            out |= {c for c, _src in read_ref_page(Path(root) / book, f.name)[0].values() if c}
    except Exception:      # noqa: BLE001
        pass
    return frozenset(out)


def ref_char_reader(root: Path, book: str):
    """格键 → 整理本字（与 `cand_gate.read_ref_page` 同一读法：chars.align_char → coord.ref_char → alt_draft），按页缓存；读不到 None。"""
    pages: dict[int, dict] = {}

    def of(k: str):
        try:
            pg = int(k.split(":")[1])
            if pg not in pages:
                from ..cand_gate import read_ref_page
                pages[pg] = read_ref_page(Path(root) / book, f"p{pg:04d}.json")[0]
            return (pages[pg].get(k) or (None, ""))[0]
        except Exception:      # noqa: BLE001
            return None
    return of


CAP = 20           # 每字最多几例（人审、自动合计；人审例超过的不撤）
THIN = 3           # 丙档只在这个字现有例数不足这么多时进，补到这么多为止
PER_BOOK = 2       # 同一个字每册最多进几例，让例来自不同的册
SIM_MODEL = "models/glyph_sim_base_v1/model.pt"   # 挑例用的向量：5a 跨书通用底座（各书同一把尺；字体模型的向量挑不出区别，见文档第九节）
DUP_SIM = 0.975   # 候选与这个字已有某例的向量相似度 ≥ 这个数算重复，不进
FAR_SIM = 0.75    # 这个字已有 ≥ `thin` 例时，候选与已有例最大相似度 < 这个数算离群，不自动进、记进报告
MATCH_REF_GAP = 0.003   # match_ref：放行字的库覆盖度领先别的候选字不到这么多不进（A24 11-13 盲读：≥0.003 的 96 格 0 错，以下错 4～10%）
CONTEXT_CHARS = frozenset("己已巳日曰")   # 按文意定的字组：刻形分不开，机器放行格不进库
STEAL_CELLS_MAX = 8000     # 抢首位核验每册最多拿多少已放行格去模拟（0＝不限）
STEAL_CHECK = False        # 抢首位核验缺省关：史記第 02 册真格实测分不开好坏、每册 20–40 分钟（见文档第三节），要用的书在 workspace.yaml 开
INK_MIN = 0.03
TRIES = 3          # 每个空位最多试几格（核验不过就换下一格）


def apply_problem(ws_dir: Path | str | None = None) -> str | None:
    """入库前核本机能不能安全推上中心库（2026-11-18，全唐文开 auto_backfill 前查的洞）。有问题返回说明。

    - ``GUJI_GLYPH_DB`` 指着别的书的库（借库跑批）：回库会写进那个库；
    - 本机是部分副本（``db pull --exclude``）：回库只留在本机，``db sync`` 推不上去；
    - glyph.db 比数据目录的字形账本旧（``db pull --no-rebuild``）：之后导出会用旧库盖掉账本、删别人新加的刻例。
    不是中心库工作区（没有 ``.central.json``）的不查。"""
    from .._cv import central_marker, workspace_root
    from ..datastore.workcopy import GLYPH_DB_STALE, data_dir, read_state
    from .central_glyph import foreign_glyph_db
    ws = Path(ws_dir) if ws_dir else Path(workspace_root())
    if not central_marker(ws):
        return None
    bad = foreign_glyph_db(ws)
    if bad:
        return bad
    st = read_state(data_dir(ws)) or {}
    if st.get("exclude"):
        return (f"本机是部分副本（pull 时排除了 {st['exclude']}），回库推不上中心库；到有完整副本的机器上 "
                f"`guji db pull` 后再 `guji glyph-db backfill --books … --apply`")
    if st.get(GLYPH_DB_STALE):
        return "本机 glyph.db 比字形账本旧（上次 pull 带了 --no-rebuild）：先 `guji db sync` 或 `guji db pull` 让它重建再回库"
    return None


def config(ws_dir: Path | str | None) -> dict | None:
    """`workspace.yaml` 的 `glyph_lib.auto_backfill`：false → None（关）；没写或 true → 缺省参数（缺省开）；
    写成对象可改 `channels`（收哪些通道）、`tier_c`（其中哪些算丙档）、`cap`、`thin`、`per_book`、`dup_sim`、`far_sim`、
    `match_ref_gap`、`steal_check`（抢首位核验，缺省关）、`steal_cells_max`（每册回放格数上限，0＝不限）。"""
    import yaml
    y = Path(ws_dir or ".") / "workspace.yaml"
    cfg = (yaml.safe_load(y.read_text(encoding="utf-8")) or {}) if y.exists() else {}
    v = (cfg.get("glyph_lib") or {}).get("auto_backfill", True)
    if v is None:
        v = True
    if v is False:
        return None
    v = v if isinstance(v, dict) else {}
    known = ("channels", "tier_c", "cap", "thin", "per_book", "dup_sim", "far_sim", "match_ref_gap",
             "steal_check", "steal_cells_max")
    extra = set(v) - set(known)
    if extra:
        raise SystemExit(f"glyph_lib.auto_backfill 只认 {'、'.join(known)}，不认 {sorted(extra)}")
    out = {"channels": tuple(v.get("channels") or CHANNELS), "cap": int(v.get("cap") or CAP)}
    if "tier_c" in v:
        out["tier_c"] = tuple(v["tier_c"] or ())
    for k in ("thin", "per_book"):
        if k in v:
            out[k] = int(v[k])
    for k in ("dup_sim", "far_sim", "match_ref_gap"):
        if k in v:
            out[k] = float(v[k])
    if "steal_check" in v:
        out["steal_check"] = bool(v["steal_check"])
    if "steal_cells_max" in v:
        out["steal_cells_max"] = int(v["steal_cells_max"] or 0)
    return out


def lib_state(db_path: Path | str) -> dict:
    """现库的三样：在库实例、撤过的实例、各字现有刻例数。

    刻例数要连 `instances` 数：撤库不删 `exemplars` 的行，只数 `exemplars` 会把撤掉的也算进去。
    **借来的刻例不算**（`borrowed` 表）：借库的书（新书冷启动）库里装着被借那本书的几万例，把它们算成「已有例」，
    本书一例都没有的字也会被当成不缺例而永远不补（脉经 11-18：本书 570 个字头，连借库数是 4,336 个）。"""
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        has_borrowed = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='borrowed'").fetchone()
        own = " WHERE e.instance_id NOT IN (SELECT instance_id FROM borrowed)" if has_borrowed else ""
        # 册改过名（册 yaml aliases，殿本 vol01→01）：库里实例号挂旧名，候选格键是现名。两种写法都放进集合，
        # 「在不在库／撤没撤过」才比得上；不然旧名下已有的格会按现名再进一份（12-01，同 #1485）。
        from ..feedback.glyph_audit import book_aliases, renamed_iid
        from .glyph_evicted import evicted_now_db
        amap = book_aliases()
        both = (lambda ids: {y for x in ids for y in (x, renamed_iid(x, amap))}) if amap else set
        return {
            "in_lib": both(r[0] for r in c.execute("SELECT instance_id FROM admissions")),
            "evicted": both(evicted_now_db(c)),            # evict 后又 admit 的算在库（12-04）
            "counts": collections.Counter(r[0] for r in c.execute(
                "SELECT g.char FROM exemplars e JOIN glyphs g USING(glyph_id) "
                "JOIN instances i ON i.instance_id = e.instance_id" + own)),
        }


def match_gap(gm_rec: dict | None, ch: str) -> float | None:
    """`glyph_match` 一格的候选里，放行字的覆盖度减去别的字里最高的覆盖度。放行字不在候选里（或没有这格）→ None。
    纯字符比较：同字异形的另一码位也算「别的字」，两形贴得近的格就不自动进（按刻形走，留给人或字对分类器）。"""
    cand = (gm_rec or {}).get("candidates") or []
    own = [float(c) for x, c in cand if x == ch]
    if not own:
        return None
    return max(own) - max([float(c) for x, c in cand if x != ch], default=0.0)


def check_channels(channels) -> None:
    """通道只能是乙丙档的机器通道（`CHANNELS`）的子集（GM2 12-03，AI 放行闸核查）：文意通道（context／group_flow／iron…）
    放行的字是 AI 定的，回库不经放行闸，书层或命令行写进来一律报错，不静默收。"""
    bad = [c for c in channels if c not in CHANNELS]
    if bad:
        raise SystemExit(f"放行格回库只收机器通道 {'、'.join(CHANNELS)}；不收 {bad}（AI 定的字要过放行闸，不经回库进字形库）")


VARIANT_TIE_GAP = 0.003      # 与 cv `variant_tie_gap` 同量级：放行字的库覆盖度领先伴字不到这么多，不算有独立字形证据


def _ref_pool_verdict(ch, gm_rec, state, lib_info, k, tie_gap, stat, notes, ref_chars=frozenset(), review=None) -> str:
    """同义异体、放行字＝整理本字的格，收不收（CV0 19:00Z 收窄）：返回 "pool" 或 "admit"。两条里满足任一条就照常入库：
    ① 伴字不是真对手：伴字在字形库刻例里没有、**且在本书整理本里也没出现过**（CV4 19:25Z：只看库会放过「库里只有一形而且标错」，
       如朱楓林集 為×4、脉经 黑/黒 宜/冝）；
    ② 有独立字形证据：库首位就是放行字，首位刻例来自人裁或底库（不是本书自动入库的），且领先伴字不少于 `tie_gap`。
    `lib_info`（`LibInfo`）缺省 None＝不看库，一律按「真对手、无独立证据」→ pool（旧行为，单测用）。"""
    from .._cv import variant_partners
    partners = sorted(variant_partners(ch))
    counts = state["counts"]
    real = [p for p in partners if counts.get(p, 0) > 0 or p in ref_chars]
    if lib_info is not None and not real:
        pk = (ch, "".join(partners))
        if (review or {}).get(pk) == "通过":
            stat["书线看图已通过的字对→照常入库"] += 1
            return "admit"
        stat["伴字库里没有、整理本也没出现→照常入库（记旗）"] += 1
        if notes is not None:
            notes.setdefault("flag", []).append((k, ch, "".join(partners)))
        return "admit"
    if lib_info is not None and all(lib_info.human(p) == 0 and counts.get(p, 0) <= 2 for p in real):
        stat["（单列）伴字只有1～2枚无人裁刻例，按真对手算"] += 1
    if lib_info is not None and gm_rec:
        cand = [(x, float(c)) for x, c in (gm_rec.get("candidates") or [])]
        if cand and cand[0][0] == ch:
            gap = cand[0][1] - max([c for x, c in cand if x in partners], default=0.0)
            src = lib_info.matched_src(gm_rec.get("matched_id"))
            if src in ("human", "base") and gap >= tie_gap:
                stat["有独立字形证据（库首位来自人裁／底库）→照常入库"] += 1
                if notes is not None:
                    notes.setdefault("indep", []).append(k)
                return "admit"
    return "pool"


class LibInfo:
    """回库选格要的库里信息：伴字有几枚（人裁几枚）刻例、某例属于哪类来源。`own` 是本书的实例号前缀（`v2:<册>:`）。"""

    def __init__(self, dbp, own_prefixes=()):
        self.c = sqlite3.connect(str(dbp))
        self.own = tuple(own_prefixes)
        self._h = None
        self._src: dict = {}

    def human(self, ch: str) -> int:
        if self._h is None:
            self._h = dict(self.c.execute(
                "SELECT g.char, COUNT(*) FROM exemplars e JOIN glyphs g USING(glyph_id) "
                "JOIN admissions a ON a.instance_id = e.instance_id WHERE a.provenance LIKE 'human%' "
                "AND a.provenance NOT LIKE 'human_revoked%' GROUP BY g.char"))
        return self._h.get(ch, 0)

    def matched_src(self, iid) -> str | None:
        """"human"＝人裁刻例；"auto"＝本书自动入库的；"base"＝其余（底库、字体、别书的）；查不到 None。"""
        if not iid:
            return None
        if iid not in self._src:
            r = self.c.execute("SELECT provenance FROM admissions WHERE instance_id = ?", (iid,)).fetchone()
            prov = str(r[0]) if r and r[0] else ""
            if prov.startswith("human") and not prov.startswith("human_revoked"):
                self._src[iid] = "human"
            elif any(iid.startswith(p) for p in self.own) and r is not None:
                self._src[iid] = "auto"
            else:
                self._src[iid] = "base" if (r is not None or iid) else None
        return self._src[iid]


def released_by_pair_form(r: dict) -> bool:
    """这格是不是靠异体分类器放行或改字的（CV4 12-24 给的字段，cv `seed_admit.pair_clf_admit`／`pair_form`）：
    ①`evidence.pair_form`（改了字，或 pair_clf_admit 放行时同形写入的 {from,to,pair,tier,p,rank,via}）；
    ②`evidence.pair_clf_admit`（放待审格）；③通道名 `pair_clf`。只写了 `pair_clf_admit_conflict`（冲突没放）不算放行。"""
    ev = r.get("evidence") or {}
    return bool(ev.get("pair_form") or ev.get("pair_clf_admit") or r.get("channel") == "pair_clf")


def select(cells: dict[str, dict], state: dict, human_keys: set[str], *,
           channels=CHANNELS, cap: int = CAP, tier_c=TIER_C, thin: int = THIN,
           gm: dict[str, dict] | None = None, match_ref_gap: float = MATCH_REF_GAP,
           pool: list | None = None, fold_chars: frozenset = frozenset(), ref_pool: bool = True, ref_of=None,
           lib_info=None, notes: dict | None = None, ref_chars: frozenset = frozenset(), review: dict | None = None, tie_gap: float = VARIANT_TIE_GAP,
           ) -> tuple[dict[str, list[str]], collections.Counter]:
    """从一批 `seed_admit` 格记录（格键 → 记录）里选候选：字 → 格键（乙档在前，档内覆盖度从高到低）。纯函数。

    - 乙档通道（`channels` 里不在 `tier_c` 的）：这个字现有例数不足 `cap` 就是候选；
    - 丙档通道（`tier_c`）：这个字现有例数不足 `thin` 才是候选；
    - `match_ref` 且给了 `gm`（这一册 `glyph_match` 的格记录）：放行字领先别的候选字不到 `match_ref_gap` 的不选；
    - 夹注半格靠看图裁定放行的格（`evidence.half`，cv `vis_ruling_half`）不选，有人裁的另走人裁入库；
    - 字形对照判「异」的格（`evidence.verdict == "diff"`）不选；
    - 异体分类器 pair_form 改了放行字、或靠它放行的格（`released_by_pair_form`）不选（不能拿分类器自己的判断当刻例）；
    - 同义异体字、放行字＝整理本字（`ref_of` 读 align_ref；`REF_ONLY_CHANNELS` 兜底）的格不选，进待核池（`pool`；书层归一字对 `fold_chars` 除外）；
    - 按文意定的字组（`CONTEXT_CHARS`）不选；该格已在库、已有人裁、曾被撤过库的不选。"""
    check_channels(channels)
    stat: collections.Counter = collections.Counter()
    cand: dict[str, list] = collections.defaultdict(list)
    for k, r in cells.items():
        if not r.get("admit"):
            continue
        stat["放行格"] += 1
        if (r.get("evidence") or {}).get("half") or r.get("half"):
            stat["半格看图放行"] += 1      # A23 口径（Sheldon 11-19 同意）：半格字块切偏多，没人裁过的不入库
            continue
        if (r.get("evidence") or {}).get("verdict") == "diff":
            stat["对照判异"] += 1          # 定字时字形对照判「异」：多是切坏、带框线或邻字的格（史记 11-19 抽查 11/11 是坏格）
            continue
        if released_by_pair_form(r):
            # cv 第 7 步 pair_form（异体分类器）改了放行字：这是分类器自己的判断，不能当刻例再去训练、佐证它自己（CV0 12-24 22:11Z）；
            # 不管伴字有没有出现、有没有人裁，一律不自动入库（人裁另走人裁入库）。
            stat["pair_form分类器改字→不入刻例"] += 1
            if pool is not None:
                pool.append(k)
            continue
        chan = r.get("channel")
        if chan not in channels:
            continue
        ch = r.get("char") or ""
        if len(ch) != 1 or ord(ch) < 0x2E80:
            stat["不是单个汉字"] += 1
            continue
        weak = chan in tier_c
        if state["counts"][ch] >= (thin if weak else cap):
            continue
        stat["缺例字的放行格"] += 1
        iid = f"v2:{k}"
        if ch in CONTEXT_CHARS:
            stat["文意字组"] += 1
        elif iid in state["in_lib"]:
            stat["已在库"] += 1
        elif k in human_keys:
            stat["已有人裁"] += 1
        elif iid in state["evicted"]:
            stat["曾撤过库"] += 1
        elif ref_pool and review and any(v == "进池" and c == ch for (c, _p), v in review.items()):
            stat["书线定整对进池"] += 1
            if pool is not None:
                pool.append(k)
        elif (ref_pool and ch not in fold_chars and (chan in REF_ONLY_CHANNELS or (ref_of is not None and ref_of(k) == ch))
              and has_variant_partner(ch)
              and _ref_pool_verdict(ch, gm.get(k) if gm else None, state, lib_info, k, tie_gap, stat, notes, ref_chars, review) == "pool"):
            stat["同义异体只凭参校→待核池"] += 1      # 不入刻例；列进报告 variant_ref_pool
            if pool is not None:
                pool.append(k)
        elif chan == "match_ref" and gm is not None and match_ref_gap > 0 and (
                (match_gap(gm.get(k), ch) or -1.0) < match_ref_gap):
            stat["match_ref 分差不足"] += 1
        else:
            cand[ch].append((weak, -float((r.get("evidence") or {}).get("cov") or 0), k))
    return {ch: [k for _w, _n, k in sorted(xs)] for ch, xs in cand.items()}, stat


def spread(keys: list[str], n: int) -> list[str]:
    """从排好序的格键里等距取至多 n 个（含头尾）：覆盖度高低都取到，候选之间才有区别可挑。"""
    if n <= 0:
        return []
    if len(keys) <= n:
        return list(keys)
    if n == 1:
        return [keys[0]]
    return [keys[round(i * (len(keys) - 1) / (n - 1))] for i in range(n)]


def pick_diverse(exist, cands: list[tuple], room: int, *, n_exist: int, thin: int = THIN,
                 dup_sim: float = DUP_SIM, far_sim: float = FAR_SIM) -> tuple[list[tuple[int, float | None]], dict[int, tuple[str, float]]]:
    """挑有区别的例。`exist`＝这个字已有例的向量（行已单位化，可为空）；`cands`＝[(向量, 是否丙档)]，按优先序。

    每次在乙档（没有了再丙档；丙档只在总例数不足 `thin` 时用）里挑**离已有例最远**的那个，挑中的并入已有例再挑下一个，
    挑满 `room` 个为止。与已有某例相似度 ≥ `dup_sim` 的算重复；总例数已 ≥ `thin` 而与已有例最大相似度 < `far_sim` 的算离群
    （可能是新写法，也可能是坏图或别的字，不自动进）。返回（[(候选下标, 入选时与已有例的最大相似度)]，{下标: (原因, 相似度)}）。纯函数。"""
    import numpy as np
    E = [np.asarray(e, dtype=np.float32) for e in (exist if exist is not None else [])]
    left = list(range(len(cands)))
    chosen: list[tuple[int, float | None]] = []
    dropped: dict[int, tuple[str, float]] = {}
    n = n_exist
    while len(chosen) < room and left:
        sims = {i: (max(float(np.dot(e, cands[i][0])) for e in E) if E else None) for i in left}
        for i in list(left):
            m = sims[i]
            if m is None:
                continue
            if m >= dup_sim:
                dropped[i] = ("dup", round(m, 4))
            elif n >= thin and m < far_sim:
                dropped[i] = ("far", round(m, 4))
            if i in dropped:
                left.remove(i)
        best = None
        for weak in (False, True):
            if weak and n >= thin:
                break
            pool = [i for i in left if bool(cands[i][1]) == weak]
            if pool:
                best = pool[0] if not E else min(pool, key=lambda i: sims[i])
                break
        if best is None:
            break
        m = sims[best]
        chosen.append((best, None if m is None else round(m, 4)))
        E.append(np.asarray(cands[best][0], dtype=np.float32))
        left.remove(best)
        n += 1
    return chosen, dropped


def lib_patches(db_path: Path | str, ch: str) -> list[bytes]:
    """这个字本书现有刻例的库图（借来的不算）。"""
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        has_borrowed = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='borrowed'").fetchone()
        own = " AND e.instance_id NOT IN (SELECT instance_id FROM borrowed)" if has_borrowed else ""
        return [r[0] for r in c.execute(
            "SELECT i.patch_png FROM exemplars e JOIN glyphs g USING(glyph_id) "
            "JOIN instances i ON i.instance_id = e.instance_id WHERE g.char = ?" + own, (ch,))]


def _seed_cells(root: Path, book: str, step: str) -> dict[str, dict]:
    """一册某步产物里的格记录 {格号: 记录}。**非收尾步**（cell_shrink／glyph_match）改用备选切法的列取 `alt_columns` 那份
    （收尾 `alt_cols`）：备选列与主切法格号同号不同格，直接读 `columns` 会在这些列上拿到邻格的 patch_key（脉经 3／5 册，MJ 12-24）。"""
    from ..alt_cut import page_alt_cols, pick_columns
    out: dict[str, dict] = {}
    decide = is_decide_step(step)
    for f in sorted(decide_pages(root, book) if decide else (root / book / step).glob("p*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        pm = d[next(iter(d))]
        if decide:
            cols = pm.get("columns") or pm.get("char_index", {}).get("columns") or []
        else:
            ci = pm if pm.get("columns") is not None else pm.get("char_index", {})
            try:
                cols = pick_columns(ci, page_alt_cols(root / book, int(f.stem[1:])))
            except ValueError:
                cols = ci.get("columns") or []
        for col in cols:
            for r in col.get("chars") or []:
                out[r["id"]] = r
    return out


class Verifier:
    """字体模板核验：库里实际会存的图（canonical）过字体模型，模板首位＝放行字才算过。"""

    def __init__(self):
        import numpy as np
        from .._cv import clustering_cnn_candidates as cc
        from .._cv import load_current
        pk = load_current()
        m = np.asarray(pk.mat, dtype=np.float32)
        self.mat = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)
        self.names = list(pk.chars)
        self.cnn = cc.CnnCandidates()
        self.np = np
        try:
            from .._cv import sim_load_net
            self.sim = sim_load_net(SIM_MODEL)
        except Exception as e:      # noqa: BLE001 —— 没有底座模型（没 `guji model fetch`）：不挑，按序取，摘要里报
            self.sim, self.sim_error = None, f"{type(e).__name__}: {e}"

    def _sim(self, norms: list):
        """归一图 → 单位化的 5a 底座向量；没有模型时 None。"""
        if self.sim is None or not norms:
            return None
        from .._cv import sim_embed
        z = self.np.asarray(sim_embed(self.sim, norms), dtype=self.np.float32)
        return z / (self.np.linalg.norm(z, axis=1, keepdims=True) + 1e-9)

    def check(self, bin_img, ch: str) -> dict:
        from .._cv import normalize_patch, to_canonical
        np = self.np
        x = normalize_patch(to_canonical(bin_img))
        q = np.asarray(self.cnn.embed([x]), dtype=np.float32)[0]
        sc = self.mat @ (q / (np.linalg.norm(q) + 1e-9))
        o = np.argsort(-sc)[:2]
        ink = float(x.mean())
        top, second = self.names[int(o[0])], self.names[int(o[1])]
        return {"ok": top == ch and ink > INK_MIN, "tpl_top1": top, "tpl_top2": second,
                "tpl_margin": round(float(sc[o[0]] - sc[o[1]]), 4), "ink": round(ink, 4),
                "emb": None if (z := self._sim([x])) is None else z[0]}

    def embed_lib(self, pngs: list[bytes]) -> list:
        """库图（已是 canonical）→ 向量，与 `check` 里候选的向量同一口径。"""
        import cv2
        from .._cv import normalize_patch
        np = self.np
        xs = []
        for png in pngs:
            img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
            if img is not None:
                xs.append(normalize_patch(img))
        z = self._sim(xs)
        return [] if z is None else list(z)


def _knn_params(ctx) -> dict:
    """这一册 `glyph_match` 的 kNN 参数（探针要和 5a 同一口径）；取不到用 cv 缺省。"""
    try:
        p = ctx.params_for(ctx.pipeline.step("glyph_match"))
        return {"knn_k": int(p.knn_k), "per_char": int(p.knn_per_char), "per_char_top": int(p.knn_per_char_top)}
    except Exception:      # noqa: BLE001
        return {"knn_k": 10, "per_char": 0, "per_char_top": 0}


def _norm(bin_img):
    """字块二值图 → 归一图，与入库存图、`Verifier.check` 同一口径。"""
    from .._cv import normalize_patch, to_canonical
    return normalize_patch(to_canonical(bin_img))


def steal_drop(sim: dict, new_chars: set[str]) -> dict[str, list[str]]:
    """回库模拟结果 → 该拦下的新字：抢了已放行格的库首位（harm）、又没救回任何格（help）的。字 → 被抢的格键。纯函数。"""
    harm, helped = sim.get("harm") or {}, sim.get("help") or {}
    return {ch: list(keys) for ch, keys in harm.items() if ch in new_chars and keys and not helped.get(ch)}


def steal_gate(book: str, book_picks: list, sa: dict, cs: dict, ctx, dbp, *, cells_max: int = STEAL_CELLS_MAX,
               probe_cls=None, say=None) -> tuple[dict[str, list[str]], dict]:
    """抢首位核验（2026-11-18，史記 r80）：把这一册核验过的候选整批加进库做模拟，看本册已放行格谁的库首位被抢。

    返回（该拦下的字 → 被抢的格键，统计）。探针载入不了时不闸，统计里记 `skipped`（12-07 起探针在本包，正常不会走到）。
    已放行格超过 `cells_max` 时等距抽样（记 `sampled`）；每格要取字块图，量大，所以设上限。"""
    import time
    import cv2
    import numpy as np
    from .._cv import binarize_page
    t0 = time.monotonic()
    info: dict = {"book": book, "new": len(book_picks)}
    if probe_cls is None:
        try:
            from .backfill_probe import BackfillProbe as probe_cls
        except Exception:      # noqa: BLE001
            info["skipped"] = "抢首位核验探针（ops/backfill_probe）载入失败，这一册没做抢首位核验、候选照常进库"
            if say:
                say("  ⚠ " + info["skipped"])
            return {}, info
    new_keys = {k for _ch, k, *_ in book_picks}
    new_items = [(k, ch, _norm(cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)))
                 for ch, k, png, _m, _v in book_picks]
    keys = sorted(k for k, r in sa.items() if r.get("admit") and k not in new_keys
                  and len(r.get("char") or "") == 1 and (cs.get(k) or {}).get("patch_key"))
    if cells_max and len(keys) > cells_max:
        step = len(keys) / cells_max
        keys = [keys[int(i * step)] for i in range(cells_max)]
        info["sampled"] = True
    cells = []
    for k in keys:
        try:
            img = ctx.image("char_patch", cs[k]["patch_key"])
        except Exception:      # noqa: BLE001
            img = None
        if img is not None:
            cells.append((k, sa[k]["char"], _norm(binarize_page(img, edge_margin=0))))
    t1 = time.monotonic()
    probe = probe_cls(str(dbp), **_knn_params(ctx))
    sim = probe.steal_check(new_items, cells)
    drop = steal_drop(sim, {ch for ch, *_ in book_picks})
    info.update(cells=sim.get("cells", len(cells)), checked=sim.get("checked"),
                harm={c: len(v) for c, v in (sim.get("harm") or {}).items()},
                help={c: len(v) for c, v in (sim.get("help") or {}).items()}, dropped=sorted(drop),
                img_s=round(t1 - t0, 1), sim_s=round(time.monotonic() - t1, 1))
    return drop, info


def run(books: list[str], *, apply: bool = False, batch: str | None = None,
        channels=CHANNELS, cap: int = CAP, tier_c=TIER_C, thin: int = THIN, per_book: int = PER_BOOK,
        dup_sim: float = DUP_SIM, far_sim: float = FAR_SIM, match_ref_gap: float = MATCH_REF_GAP,
        verifier=None, log=None, report: str | None = None,
        steal_check: bool = STEAL_CHECK, steal_cells_max: int = STEAL_CELLS_MAX, probe_cls=None,
        pool: str | None = None) -> dict:
    """对 `books` 各册跑一遍选格、核验、挑有区别的例、抢首位核验、（`apply` 时）入库。返回报告。

    `pool`（一次性补历史册用，配 `run_pools`）：只选格、核验，把核验过的候选连图和向量存成这个 pickle，
    不挑、不入库；各册可以并行各出一份，再合起来统一挑。"""
    import cv2
    from .._cv import (EventLog, ImageCache, ProductStore, RunContext,
                       binarize_page, glyph_db_path, load_book, products_root)
    say = log or (lambda *_: None)
    if apply:
        bad = apply_problem()
        if bad:
            raise SystemExit("✗ 放行格回库没入库：" + bad)
    dbp, root, elog = glyph_db_path(), products_root(), EventLog()
    state = lib_state(dbp)
    human = {e.target.key for e in elog.iter_all() if e.actor == "user"}
    n_before = sum(state["counts"].values())
    chars_before = sum(1 for v in state["counts"].values() if v > 0)
    stat: collections.Counter = collections.Counter()
    picks, rejected, steal = [], [], []
    book_text_chars_all = _book_text_chars_here()   # 整理本全文里的字（取不到＝空集，退回只看包里 align_ref）
    variant_flag: dict[str, list[str]] = {}    # 「字|伴字」→ 照常入库但记旗的格（伴字库里没有、整理本也没出现）；书线、用户点选见到另一形的，进数据表整对进池
    variant_indep: dict[str, list[str]] = {}   # 册 → 靠「独立字形证据」照常入库的同义异体格
    variant_pool: dict[str, list[str]] = {}    # 册 → 待核池格键（同义异体只凭参校放行的，不入库）
    blocked: set[str] = set()      # 抢首位核验拦下的字：同一次跑后面的册不再选
    cache = ImageCache()
    clash_ids = _borrowed_ids(dbp)
    embs: dict[str, list] = {}     # 字 → 已有例（库里的＋这次已挑中的）的向量
    pooled: list[dict] = []
    for b in books:
        sa = _seed_cells(root, b, "seed_admit")
        cs = _seed_cells(root, b, "cell_shrink")
        gm = _seed_cells(root, b, "glyph_match") if match_ref_gap > 0 and "match_ref" in channels else None
        ref_pool_b: list = []
        notes_b: dict = {}
        lib_info_b = LibInfo(dbp, ("v2:",))      # 本书＝整部书：本机库里 v2: 开头的（各册）自动例都算本书自动例
        cand, st = select(sa, state, human, channels=channels, cap=cap, tier_c=tier_c, thin=thin,
                          gm=gm, match_ref_gap=match_ref_gap, pool=ref_pool_b, fold_chars=_book_fold_chars(),
                          ref_of=ref_char_reader(root, b),
                          lib_info=lib_info_b, notes=notes_b, ref_chars=book_ref_chars(root, b) | book_text_chars_all,
                          review=_book_pair_review())
        if ref_pool_b:
            variant_pool.setdefault(b, []).extend(ref_pool_b)
        for k_, ch_, pt_ in notes_b.get("flag", []):
            variant_flag.setdefault(f"{ch_}|{pt_}", []).append(f"{b}:{k_}")
        if notes_b.get("indep"):
            variant_indep.setdefault(b, []).extend(notes_b["indep"])
        stat.update(st)
        for ch in blocked & set(cand):
            stat["前册已拦"] += len(cand.pop(ch))
        if not cand:
            continue
        flags_b = seg_flags(root, b, [k for ks in cand.values() for k in ks])
        verifier = verifier or Verifier()
        ctx = RunContext(load_book(b), ProductStore(), cache, log=lambda *_: None)
        n0 = len(picks)
        gv, gate_n = None, [0, 0]       # 写入闸（GUJI-884）：书文现行格框核；[被核, 不符]
        from ..cell_box_gate import gate_on
        if gate_on():
            try:
                from ..cell_at import Vol
                from ..review.seg_defect import book_id_of
                gv = Vol(book_id_of(workspace_root()), b)
                gv.products = root / b
            except Exception:      # noqa: BLE001 —— 读不到书文：不核（单列报数），不挡回库
                gv = None
        for ch, keys in sorted(cand.items()):
            have = state["counts"][ch]
            room = min(per_book, cap - have)
            if room <= 0:
                continue
            strong = [k for k in keys if sa[k].get("channel") not in tier_c]
            weak = [k for k in keys if sa[k].get("channel") in tier_c] if have < thin else []
            ok = []       # 核验过的候选：(格键, 是否丙档, 库图 png, meta, 核验结果, 向量)
            for k in spread(strong, room * TRIES) + weak[:min(room, thin - have) * TRIES]:
                if f"v2:{k}" in clash_ids:
                    stat["与借来的刻例同号"] += 1     # 见 consumers.borrowed_clash：进了会贴错图
                    continue
                gate_u = None
                if gv is not None:
                    from ..cell_box_gate import check_cell, pack_box
                    _m = re.fullmatch(r"(\d+):(\d+):(\d+)([ab]*)", ":".join(k.split(":")[1:]))
                    _addr = ":".join(k.split(":")[1:])
                    _box = pack_box(root / b, int(_m[1]), int(_m[2]), int(_m[3]), _m[4]) if _m else None
                    g = check_cell(gv, _addr, _box)
                    if g["结论"] == "未核":
                        stat["框闸未核（书文没这册）"] += 1
                    else:
                        gate_n[0] += 1
                        if g["结论"] == "不符":
                            gate_n[1] += 1
                            stat["框对不上现行格→不收"] += 1
                            rejected.append({"key": k, "char": ch, "reason": "box_gate", **{x: g[x] for x in ("u", "iou", "原因") if x in g}})
                            continue
                        gate_u = g["u"]
                pk = (cs.get(k) or {}).get("patch_key")
                try:
                    img = ctx.image("char_patch", pk) if pk else None
                except Exception:      # noqa: BLE001 —— 原图或缓存取不到，这格跳过
                    img = None
                if img is None:
                    stat["取不到字块"] += 1
                    continue
                bin_img = binarize_page(img, edge_margin=0)
                v = verifier.check(bin_img, ch)
                emb = v.pop("emb", None)
                r = sa[k]
                ev = r.get("evidence") or {}
                is_weak = r.get("channel") in tier_c
                meta = {"channel": r.get("channel"), "tier": "c" if is_weak else "b", "verdict": ev.get("verdict"),
                        "cov": ev.get("cov"), "patch_key": pk, **({"u": gate_u} if gate_u is not None else {})}
                if k in flags_b:      # 只记旗不跳过（CV0 12-24）：写进事件和入库证据，报告里单列，要查随时能捞
                    meta["seg_flags"] = flags_b[k]
                    stat["切分旗命中(只记旗)"] += 1
                if not v.pop("ok"):
                    stat["核验不过"] += 1
                    rejected.append({"key": k, "char": ch, **meta, **v})
                    continue
                ok.append((k, is_weak, cv2.imencode(".png", bin_img)[1].tobytes(), meta, v, emb))
            if not ok:
                continue
            if pool:
                pooled.extend({"char": ch, "key": k, "weak": w, "png": png, "meta": meta, "verify": v, "emb": emb}
                              for k, w, png, meta, v, emb in ok)
                continue
            if ch not in embs:
                embs[ch] = list(verifier.embed_lib(lib_patches(dbp, ch))) if have and ok[0][5] is not None else []
            if ok[0][5] is None:       # 没有底座模型、给不出向量：不挑，按序取
                stat["没有底座模型没挑"] += min(room, len(ok))
                chosen, dropped = [(i, None) for i in range(min(room, len(ok)))], {}
            else:
                chosen, dropped = pick_diverse(embs[ch], [(o[5], o[1]) for o in ok], room, n_exist=have,
                                               thin=thin, dup_sim=dup_sim, far_sim=far_sim)
            for i, (why, sim) in dropped.items():
                k, _w, _png, meta, v, _e = ok[i]
                stat["与已有例重复" if why == "dup" else "离群没进"] += 1
                if why == "far":
                    rejected.append({"key": k, "char": ch, **meta, **v, "reason": "far", "sim": sim})
            for i, sim in chosen:
                k, _w, png, meta, v, emb = ok[i]
                if sim is not None:
                    v = {**v, "sim": sim}
                picks.append((ch, k, png, meta, v))
                if emb is not None:
                    embs[ch].append(emb)
                state["counts"][ch] += 1
                state["in_lib"].add(f"v2:{k}")
        from ..cell_box_gate import batch_bad
        if batch_bad(gate_n[0], gate_n[1]) and len(picks) > n0:
            # 同批多数框对不上＝这一册的格址与书文现行版本整体错位：整批拒（同 anchor_check 的整批规矩）
            stat["框闸整批拒"] += len(picks) - n0
            for ch, k, png, meta, v in picks[n0:]:
                rejected.append({"key": k, "char": ch, "reason": "box_gate_batch"})
                state["counts"][ch] -= 1
                state["in_lib"].discard(f"v2:{k}")
                embs.pop(ch, None)
            del picks[n0:]
        if steal_check and len(picks) > n0:
            # 抢首位核验：这一册的候选整批模拟进库，只害不帮的字整字不进（同一字的几格一起退），等人裁
            try:
                drop, info = steal_gate(b, picks[n0:], sa, cs, ctx, dbp, cells_max=steal_cells_max,
                                        probe_cls=probe_cls, say=say)
            except Exception as e:      # noqa: BLE001 —— 核验自己出错不挡回库，报出来
                drop, info = {}, {"book": b, "error": f"{type(e).__name__}: {e}"}
                say(f"  ⚠ {b}: 抢首位核验出错，这一册没闸：{info['error']}")
            steal.append(info)
            blocked |= set(drop)
            if drop:
                kept = []
                for ch, k, png, meta, v in picks[n0:]:
                    if ch in drop:
                        stat["抢常用字首位"] += 1
                        rejected.append({"key": k, "char": ch, **meta, **v, "reason": "near_common",
                                         "harm": drop[ch][:20]})
                        state["counts"][ch] -= 1
                        state["in_lib"].discard(f"v2:{k}")
                        embs.pop(ch, None)      # 被拦的例不算已有例：向量丢掉，要用时从库里重算
                    else:
                        kept.append((ch, k, png, meta, v))
                picks[n0:] = kept
        say(f"  {b}: 候选字 {len(cand)}，累计可入库 {len(picks)} 格")
    batch = batch or f"auto-backfill-{datetime.date.today():%Y%m%d}"
    rep = {"db": str(dbp), "books": books, "batch": batch, "apply": apply, "channels": list(channels), "cap": cap,
           "tier_c": list(tier_c), "thin": thin, "per_book": per_book, "dup_sim": dup_sim, "far_sim": far_sim,
           "match_ref_gap": match_ref_gap,
           "variant_ref_pool": variant_pool, "variant_indep": variant_indep, "variant_flag_pairs": {k: len(v) for k, v in variant_flag.items()},
           "variant_flag_list": [[v[0].split(":", 1)[0], k.split("|")[0], k.split("|")[1], len(v)] for k, v in sorted(variant_flag.items()) if len(v) >= 5],   # 出单：书、字、伴字、枚数；只看入库满 5 枚的字对
           "stat": dict(stat), "picks": len(picks), "chars": len({p[0] for p in picks}), "steal_check": steal if steal_check else None,
           "lib_before": {"instances": n_before, "chars": chars_before},
           "seg_flagged": [{"key": k, "char": ch, **meta.get("seg_flags", {})} for ch, k, _p, meta, _v in picks if meta.get("seg_flags")],
           "rejected": rejected, "picked": [{"key": k, "char": ch, **meta, **v} for ch, k, _p, meta, v in picks]}
    if pool:
        import pickle
        Path(pool).write_bytes(pickle.dumps(pooled, protocol=4))
        rep["pooled"] = len(pooled)
    if apply and picks and not pool:
        rep.update(admit(picks, batch, dbp=dbp, elog=elog))
    if report:
        Path(report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def run_pools(paths: list[str], *, apply: bool = False, batch: str | None = None, cap: int = CAP, thin: int = THIN,
              per_book: int = PER_BOOK, dup_sim: float = DUP_SIM, far_sim: float = FAR_SIM, verifier=None,
              log=None, report: str | None = None) -> dict:
    """一次性补历史册的第二步：把各册 `run(..., pool=…)` 存下的候选合起来，按册序统一挑有区别的例、（`apply` 时）入库。

    候选已核验过，这里不再取图，也**不做抢首位核验**（`steal_check` 开了也不生效，补完按轮事后核）；对着现库重查一遍「已在库／已有人裁／撤过库」，上限、每册每字几例、去重、离群同 `run`。"""
    import pickle
    from .._cv import EventLog, glyph_db_path
    say = log or (lambda *_: None)
    if apply:
        bad = apply_problem()
        if bad:
            raise SystemExit("✗ 放行格回库没入库：" + bad)
    dbp, elog = glyph_db_path(), EventLog()
    state = lib_state(dbp)
    human = {e.target.key for e in elog.iter_all() if e.actor == "user"}
    n_before = sum(state["counts"].values())
    chars_before = sum(1 for v in state["counts"].values() if v > 0)
    stat: collections.Counter = collections.Counter()
    picks, rejected, embs = [], [], {}
    for path in sorted(paths):
        by_char: dict[str, list] = collections.defaultdict(list)
        for it in pickle.loads(Path(path).read_bytes()):
            iid = f"v2:{it['key']}"
            if iid in state["in_lib"] or it["key"] in human or iid in state["evicted"]:
                stat["已在库或已有人裁"] += 1
                continue
            if (it.get("meta") or {}).get("verdict") == "diff":
                stat["对照判异"] += 1             # 旧版攒的池子里可能有，取池时也挡
                continue
            by_char[it["char"]].append(it)
        stat["候选"] += sum(len(v) for v in by_char.values())
        for ch, items in sorted(by_char.items()):
            have = state["counts"][ch]
            room = min(per_book, cap - have)
            if room <= 0:
                continue
            if ch not in embs:
                verifier = verifier or Verifier()
                embs[ch] = list(verifier.embed_lib(lib_patches(dbp, ch))) if have else []
            chosen, dropped = pick_diverse(embs[ch], [(it["emb"], it["weak"]) for it in items], room, n_exist=have,
                                           thin=thin, dup_sim=dup_sim, far_sim=far_sim)
            for i, (why, sim) in dropped.items():
                stat["与已有例重复" if why == "dup" else "离群没进"] += 1
                if why == "far":
                    it = items[i]
                    rejected.append({"key": it["key"], "char": ch, **it["meta"], **it["verify"], "reason": "far", "sim": sim})
            for i, sim in chosen:
                it = items[i]
                v = {**it["verify"], **({"sim": sim} if sim is not None else {})}
                picks.append((ch, it["key"], it["png"], it["meta"], v))
                embs[ch].append(it["emb"])
                state["counts"][ch] += 1
                state["in_lib"].add(f"v2:{it['key']}")
        say(f"  {Path(path).name}: 累计可入库 {len(picks)} 格")
    batch = batch or f"auto-backfill-{datetime.date.today():%Y%m%d}"
    rep = {"db": str(dbp), "pools": sorted(paths), "batch": batch, "apply": apply, "cap": cap, "thin": thin,
           "per_book": per_book, "dup_sim": dup_sim, "far_sim": far_sim, "stat": dict(stat), "picks": len(picks),
           "chars": len({p[0] for p in picks}), "steal_check": None,
           "lib_before": {"instances": n_before, "chars": chars_before},
           "rejected": rejected, "picked": [{"key": k, "char": ch, **meta, **v} for ch, k, _p, meta, v in picks]}
    if apply and picks:
        rep.update(admit(picks, batch, dbp=dbp, elog=elog))
    if report:
        Path(report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def backfill_payload(ch: str, meta: dict, verify: dict) -> dict:
    """放行格回库 `confirm` 事件的 payload。OCR 通道原叫 `payload.channel`，与裁定事件的来源 `channel` 撞名
    （2026-11-27）：改叫 `ocr_channel`；来源三字段写 `machine／lib_backfill／script`。重放读法见
    `feedback/consumers.py::_backfill_meta`（老事件没有 `ocr_channel`，其 `channel` 就是 OCR 通道）。"""
    from ..feedback.levels import provenance
    return {"v": "confirm", "shape": ch, "source": "auto", "backfill": True,
            **{x: y for x, y in meta.items() if x != "channel"},
            "ocr_channel": meta.get("channel"), "verify": verify,
            **provenance("machine", "lib_backfill", "script")}


def admit(picks: list[tuple], batch: str, *, dbp=None, elog=None) -> dict:
    """把挑好的格（字, 格键, 库图 png, meta, 核验结果）入库：先写可重放的 `confirm` 事件，再进库、记账、导出账本。"""
    from .._cv import (EventLog, EventTarget, GlyphDB, ProductStore, enrich_events, export_store, glyph_db_path,
                       glyph_store_path, make_event)
    dbp = dbp or glyph_db_path()
    elog = elog or EventLog()
    rep: dict = {}
    clash = _borrowed_ids(dbp)
    if clash:      # 选格时已跳过；`--from-pool` 等别的来路再挡一道，进了会贴错图（consumers.borrowed_clash）
        n0 = len(picks)
        picks = [x for x in picks if f"v2:{x[1]}" not in clash]
        if len(picks) != n0:
            rep["borrowed_clash"] = n0 - len(picks)
    _ensure_book_edition(dbp)
    base = elog.latest_seq(batch)
    evs = []
    for i, (ch, k, png, meta, v) in enumerate(picks, 1):
        bk, pg, col, slot = k.split(":")
        slot = slot.rstrip("ab")          # 半格（19a／19b）：格号取数字部分，键仍带后缀（同库里现有刻例）
        evs.append(make_event(batch, base + i, "confirm",
                              EventTarget(step=RULING_STEP, unit="cell", key=k, book=bk,
                                          page=int(pg), col=int(col), slot=int(slot)),
                              backfill_payload(ch, meta, v),
                              actor="model"))
    # 先补锚（带产物页表的 source_rev）、先写事件日志，再进库：换过图源的册（yaml 有 source_rev）
    # 不带锚的事件会被日志拒写，原先这时库里已进了刻例、却没有事件，重放会丢（史记 36、42 册，11-18）
    enrich_events(evs, store=ProductStore())
    from ..u_stamp import stamp_strict
    stamp_strict(evs)  # 盖 u 并核：册有账写不出 u 整批报错（log 不一定是 manager 的守卫子类）
    rep["events"] = elog.append(evs)
    db = GlyphDB(dbp)
    n = 0
    from ..cell_box_gate import page_bbox
    nobb = 0
    for e, (ch, k, png, meta, v) in zip(evs, picks):
        bb = page_bbox(k.split(":")[0], k)
        nobb += bb is None
        n += bool(db.admit_instance(
            f"v2:{k}", ch, png, provenance="auto", shape=ch,
            evidence={"event": e.id, "batch": batch, "source": "auto", "backfill": True,
                      **{x: meta[x] for x in ("channel", "tier", "verdict", "cov")}, "verify": v,
                      **({"seg_flags": meta["seg_flags"]} if meta.get("seg_flags") else {}),
                      **({"u": meta["u"], "vol": k.split(":")[0]} if meta.get("u") is not None else {})},      # u 连册一起记（GUJI-884，以后按 u 绑）
            page=k.split(":")[1], col=e.target.col, idx=e.target.slot, bbox=bb))
    rep["admitted"] = n
    if nobb:
        rep["bbox_missing"] = nobb      # 读不到产物、instances.bbox 写空的条数（新入库一律带框）
    # 已直接进库，给字形库消费者记账；`db sync` 取了库里的字形库时会删掉这笔账、从事件重放（`_admit_backfills`）
    elog.mark_consumed("glyphdb_admit", evs, note="放行格回库：入库时已直接进库")
    rep["export"] = export_store(db, glyph_store_path())
    db.close()
    after = lib_state(dbp)["counts"]
    rep["lib_after"] = {"instances": sum(after.values()), "chars": sum(1 for x in after.values() if x > 0)}
    return rep


def _ensure_book_edition(dbp) -> None:
    """新书第一次回库时本书字形库还没有 ``meta.book_edition``，``admit_instance`` 会拒写——而那时事件已经写进日志，
    留下半截（汉书 01，GM2 11-28）。所以写事件之前先补：取 ``workspace.yaml`` 的 ``id``（书 id），只写 meta 一行。
    不用 ``guji glyph-db set-edition``：它把库里**所有**刻本字形行（含借来的别书刻例）改归本书，导出时借来的就混进本书真源。"""
    import yaml
    from .._cv import GlyphDB, workspace_root
    db = GlyphDB(dbp)
    try:
        if db.book_edition():
            return
        y = Path(workspace_root()) / "workspace.yaml"
        ws_id = str(((yaml.safe_load(y.read_text(encoding="utf-8")) or {}) if y.exists() else {}).get("id") or "")
        if not ws_id:
            raise SystemExit("✗ 放行格回库没入库：本书字形库没有 meta.book_edition，workspace.yaml 也没写 id；"
                             "先在本书字形库 meta.jsonl 写 book_edition（书 id）")
        db.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('book_edition', ?)", (ws_id,))
        db.conn.commit()
    finally:
        db.close()


def _borrowed_ids(dbp) -> frozenset[str]:
    """进库会贴错图的同号 id：库里借来的别书刻例（``borrowed`` 表）。没借、读不了都是空；装的 cv 自己会摘掉
    借来那份（cv #1989，见 ``consumers.cv_handles_borrow_clash``）时也是空，本书同号格照常选、照常进。"""
    import sqlite3
    from ..feedback.consumers import cv_handles_borrow_clash
    if cv_handles_borrow_clash():
        return frozenset()
    try:
        with closing(sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)) as c:
            return frozenset(r[0] for r in c.execute("SELECT instance_id FROM borrowed"))
    except sqlite3.Error:
        return frozenset()


def summary(rep: dict) -> str:
    s = rep["stat"]
    line = (f"缺例字的放行格 {s.get('缺例字的放行格', 0)}，核验过 {rep['picks']} 格（{rep['chars']} 字），"
            f"核验不过 {s.get('核验不过', 0)}，取不到字块 {s.get('取不到字块', 0)}")
    if s.get("没有底座模型没挑"):
        line += f"（⚠ 没有 {SIM_MODEL}，{s['没有底座模型没挑']} 格没按区别挑、按序取的：先 guji model fetch）"
    for k in ("match_ref 分差不足", "与已有例重复", "离群没进", "与借来的刻例同号"):
        if s.get(k):
            line += f"，{k} {s[k]}"
    if s.get("抢常用字首位"):
        line += f"，会抢常用字首位没进 {s['抢常用字首位']} 格"
    sc = rep.get("steal_check")
    bad = [x["book"] for x in sc or [] if x.get("skipped") or x.get("error")]
    if sc is None:
        line += "（抢首位核验未开）"
    elif bad:
        line += f"（⚠ {','.join(bad)} 没做抢首位核验，候选照常进库：{(sc[0].get('skipped') or sc[0].get('error') or '')[:60]}）"
    elif sc:
        line += f"，抢首位核验 {sum(x.get('img_s', 0) + x.get('sim_s', 0) for x in sc):.0f} 秒"
    if "admitted" in rep:
        line += (f"；已入库 {rep['admitted']} 格，库 {rep['lib_before']['instances']}→{rep['lib_after']['instances']} 例、"
                 f"{rep['lib_before']['chars']}→{rep['lib_after']['chars']} 字，批次 {rep['batch']}")
    return line


def _partial_copy(ws_dir) -> bool:
    """本机数据目录是按需拉的部分副本（``db pull --exclude``）。不是中心库工作区的算否。"""
    from .._cv import central_marker
    from ..datastore.workcopy import data_dir, read_state
    ws = Path(ws_dir)
    return bool(central_marker(ws) and (read_state(data_dir(ws)) or {}).get("exclude"))


def auto_backfill(args, eng, steps: list[str]) -> None:
    """`hooks.finished`：整册跑完、`workspace.yaml` 没把 `glyph_lib.auto_backfill` 关掉 → 对这一册回库。

    只在 `--pages all` 且这次跑到了 `seed_admit` 时做；失败只提醒，不改跑批的返回码。"""
    import os
    if os.environ.get("GUJI_AUTO_BACKFILL", "1") == "0":
        return
    if str(getattr(args, "pages", "")) != "all" or not (set(steps) & set(DECIDE_STEPS)):
        return
    book = eng.book.id
    try:
        from .._cv import workspace_root
        cfg = config(workspace_root())
        if cfg is None:
            return
        if _partial_copy(workspace_root()):
            # 任务库执行方缺省按需拉（rerun_prep `GUJI_PULL_EXCLUDE=run`），回库推不上中心库：这是预期的，不报失败（GM2 11-23）
            print(f"  ⓘ 放行格回库：本机是部分副本（任务库执行方缺省如此），这里不回库；这批结果要进字形库，"
                  f"标 main 后在完整副本上 `guji db pull` 再 `guji glyph-db backfill --books {book} --apply`")
            return
        rep = run([book], apply=True, **cfg)
        print(f"  ✓ 放行格回库 {book}：{summary(rep)}"
              + ("（随下一次 guji db sync 推上中心库）" if rep.get("admitted") else ""))
    except BaseException as e:     # noqa: BLE001 —— 回库失败不算跑批失败（含配置写错的 SystemExit）
        if isinstance(e, KeyboardInterrupt):
            raise
        print(f"  ⚠ 放行格回库失败（{e}）：手动 guji glyph-db backfill --books {book} --apply")
