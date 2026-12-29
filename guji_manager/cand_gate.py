"""AI 文意判字的「候选与对位」闸（GM3 12-24，起因：CV3 查出汉书 46 格、后汉书 16 格、三国志 9 格的文意放行，正确字根本不在候选里，
三票一致也会一致地错；CV4 查出另一类：出题时书文窗口与整理本差了一两格，AI 读的是邻格的上下文，答出邻格字）。

四道闸，**全部只拦不放**，转待审，所有书、所有 AI 文意放行通道（wenyi-batch、near-wenyi、majority、写入一致闸）共用这一个文件：

1. ``ref_missing_hold``：整理本字（参校字）不在候选里、放行字又不等于整理本字 → 不放（原因码 ``ref_not_in_cand``）。
   库首位不在候选里不另拦，只在出题时补进候选（``wenyi_batch.merge_extra_cand``，CV3 D 方案：原候选＋整理本字＋库首位＋登记组＋無字）。
2. ``neighbor_shift_hold``（邻格错位闸，CV4）：放行字既不近本格整理本字、也不近库首位，却等于读序上前后 1–3 格的整理本字 → 不放。
3. ``window_shift``（出题前窗口比对闸，CV4）：书文窗口与整理本窗口逐字比，偏 0 格相同率低（<30%）、偏 ±1／±2 格相同率高（≥70%）→ 不送判。
4. ``ctx_model_hold``（Model 12-25）：cv 语料上下文模型以 ≥0.99 的把握选同组另一个字 → 不放（原因码 ``ctx_model_oppose``）。
   2、3 两条的原因码都是 ``neighbor_shift``，说明一律写「书文与整理本对位不一致」（不写「书文错位」：错的是格号标签还是书文，CV4 另有结论）。

参考实现与用例：ai-team domain/CV/CV4/错位查-1224/neighbor_shift.py、用例.tsv（68 例）；domain/CV/CV4/文意选项补全-1224/options.py。
"""
from __future__ import annotations
from . import waive as _waive

import itertools
import json
import os
import sys
from pathlib import Path
from typing import Callable

REF_NOT_IN_CAND = "ref_not_in_cand"
NEIGHBOR_SHIFT = "neighbor_shift"
MISALIGN_NOTE = "书文与整理本对位不一致"
U_CELL_NOTE = "书文这一格与现行包、整理本对不上（地址或对位待查）"    # u_cell_mismatch 的提示语（CV0 12-24 定）
OFFSETS = (-3, -2, -1, 1, 2, 3)
WIN_W = 6                     # 窗口比对：中心格左右各取几个字
WIN_MIN_COMPARABLE = 4        # 窗口比对：某个偏移下至少这么多对可比字才下结论
WIN_LOW, WIN_HIGH = 0.30, 0.70
_PLACEHOLDER = set("□〓▣○")


def neighbor_gate_on() -> bool:
    """邻格错位闸／窗口闸开关（CV0 12-24 要求先缺省关；env GUJI_NEIGHBOR_GATE=1 才开）。「参校字不在候选里」那道不受它管，缺省开。"""
    import os
    return os.environ.get("GUJI_NEIGHBOR_GATE") == "1"


def is_real(ch) -> bool:
    """真字：单字、非占位（□〓▣○）、非私用码。"""
    if not ch or not isinstance(ch, str) or len(ch) != 1 or ch in _PLACEHOLDER or ch.isspace():
        return False
    o = ord(ch)
    return not (0xE000 <= o <= 0xF8FF or o >= 0xF0000)


def _fold(c: str) -> str:
    try:
        from .charnorm import fold_trad_simp
        return fold_trad_simp(c)
    except Exception:  # noqa: BLE001
        return c


# ---------------------------------------------------------------- 闸 1：参校字不在候选里

def ref_missing_hold(value: str, ref: str | None, cand) -> str | None:
    """整理本字有（真字）、不在候选里（繁简折叠后也不在）、放行字又不等于整理本字 → 返回不放原因；否则 None。
    ``cand`` 为字串或字集合；没给候选（空）＝核不了，不在此拦（候选缺失由写入一致闸另拦）。"""
    if not is_real(ref) or not value or value == ref:
        return None
    cs = {c for c in (cand or "") if c}
    if not cs:
        return None
    if ref in cs or _fold(ref) in {_fold(c) for c in cs}:
        return None
    return f"{REF_NOT_IN_CAND}：整理本字「{ref}」不在候选「{''.join(sorted(cs))[:12]}」里，放行字「{value}」又不是整理本字，候选缺字，不放"


# ---------------------------------------------------------------- 闸 2：邻格错位

def _unchecked(check: str, what: str, err: Exception) -> None:
    """缺输入记「未检」（GUJI-903）：不静默；闸本身仍按各处写明的保守方向处理。"""
    from . import unchecked as _U
    _U.GLOBAL.note(check, what, f"读不出（{type(err).__name__}）")


def make_related(extra_groups=()) -> Callable[[str, str], bool]:
    """``related(a, b)``：同字，或同在登记近形组／同义异体并集里的一对。读不到登记表时只认同字（更严：不会因此少拦）。
    ``extra_groups``：额外的字组（每组一串字），测试和调用方可补。"""
    pairs: set = set()
    degraded: list[str] = []               # 读不出的登记（邻格错位闸遇到就不放，见 hold 里的检查；GUJI-903）
    groups: list[list[str]] = [list(g) for g in extra_groups]
    try:
        from .near_pairs import registry_variant_pairs
        pairs |= set(registry_variant_pairs())
    except (ImportError, AttributeError, OSError, ValueError, KeyError, TypeError) as e:     # 读不到＝只认同字（更严），但不静默：记未检（GUJI-903）
        _unchecked("cand_gate.related", "异体对登记表", e)
        degraded.append("异体对登记表")
    try:
        from . import _cv
        for t in ("near", "variant"):
            groups += [list(g.chars) for g in _cv.near_registry_mod.load().by_type(t)]
    except (ImportError, AttributeError, OSError, ValueError, KeyError, TypeError) as e:
        _unchecked("cand_gate.related", "形近／异体字组登记", e)
        degraded.append("形近／异体字组登记")
    try:
        from .review_pages import wenyi
        groups += [list(v) for v in wenyi.groups().values()]
    except (ImportError, AttributeError, OSError, ValueError, KeyError, TypeError) as e:
        _unchecked("cand_gate.related", "文意混用字组", e)
        degraded.append("文意混用字组")
    for g in groups:
        for a, b in itertools.combinations(sorted(set(g)), 2):
            pairs.add(frozenset((a, b)))
    rel = lambda a, b: a == b or frozenset((a, b)) in pairs      # noqa: E731
    rel.degraded = degraded                  # 非空＝有登记没读到，related 只认同字或部分对
    return rel


def norm_neighbors(nbr) -> dict[int, str | None]:
    """JSON 里键会变字符串：统一成 {int: 字|None}。"""
    out: dict[int, str | None] = {}
    for k, v in (nbr or {}).items():
        try:
            out[int(k)] = v if is_real(v) else None
        except (TypeError, ValueError):
            continue
    return out


def neighbor_shift_hold(value, own, lib_top, neighbors, related=lambda a, b: a == b):
    """邻格错位闸（CV4 参考实现）。→ (hold, 偏移列表)。条件：本格有整理本字；放行字与整理本字、库首位都不 related；
    却与前后 1–3 格里某格的整理本字 related。"""
    if not is_real(own) or not value:
        return False, []
    if related(value, own) or (lib_top and related(value, lib_top)):
        return False, []
    nb = norm_neighbors(neighbors)
    hits = [d for d in OFFSETS if nb.get(d) and related(value, nb[d])]
    return bool(hits), hits


def u_gate_on() -> bool:
    """出题前 u／账现格核的开关（CV0 12-24 同意单独缺省开，不绑邻格闸）；env GUJI_U_CELL_GATE=0 关。只管机器和 AI 的出题与放行，用户票、会员票不受它拦。"""
    return _waive.refuse_off("GUJI_U_CELL_GATE")


def u_cell_mismatch(text_char, ref, lib1, related=None, canon=None) -> str | None:
    """出题前核 u 与账现格（CV4 654）：书文里这个 u 的字是真字时，须与账现格的整理本字或库首位相同／登记异体才送判；对不上＝u 挂在别的格上
    （换包后地址没跟着挪），不送判。书文是占位（□，待审格常态）不可判，放行；整理本字、库首位都没有也核不了，放行。
    CV4 实测：三史＋脉经 374 个 u 里 ctx_window 的地址核只拦下 106，其余地址相同、框对不上的靠这一道。"""
    if not is_real(text_char):
        return None
    refs = [c for c in (ref, lib1) if is_real(c)]
    if not refs:
        return None
    rel = related or (lambda a, b: a == b)
    if canon is not None:           # 比对前先归一本书码位表（別／别、㑹／會 等）；书层异体由 related（登记异体对）管
        text_char = canon(text_char) or text_char
        refs = [canon(c) or c for c in refs]
    if any(rel(text_char, c) or _fold(text_char) == _fold(c) for c in refs):
        return None
    return f"{NEIGHBOR_SHIFT}：{U_CELL_NOTE}（书文字「{text_char}」≠账现格整理本字／库首位「{''.join(refs)}」），不送判"


# ---------------------------------------------------------------- 闸 3：书文窗口对整理本窗口

def window_shift(text_win: dict[int, str | None], ref_stream: list[str | None], n: int, *, w: int = WIN_W) -> dict:
    """书文窗口（``text_win``：{相对位置 j: 字}，j∈±w、不含 0）与整理本读序流 ``ref_stream`` 中以 n 为中心的窗口比，
    对偏移 s∈{0,±1,±2}：把书文位置 j 的字与 ref_stream[n+s+j] 比，统计相同率（两边都是真字才计）。
    → {"rate": {s: 率|None}, "comparable": {s: 可比字数}, "hold": bool, "shift": 命中的偏移|None}。
    hold＝偏 0 相同率 < 30%（可比字数够）且某个 s∈{±1,±2} 的相同率 ≥ 70%（可比字数够）。"""
    rate: dict[int, float | None] = {}
    comp: dict[int, int] = {}
    for s in (0, -1, 1, -2, 2):
        eq = tot = 0
        for j in range(-w, w + 1):
            if j == 0:
                continue
            t = text_win.get(j)
            k = n + s + j
            r = ref_stream[k] if 0 <= k < len(ref_stream) else None
            if is_real(t) and is_real(r):
                tot += 1
                eq += (t == r or _fold(t) == _fold(r))
        comp[s] = tot
        rate[s] = (eq / tot) if tot >= WIN_MIN_COMPARABLE else None
    best = None
    if rate[0] is not None and rate[0] < WIN_LOW:
        cands = [(rate[s], s) for s in (-1, 1, -2, 2) if rate[s] is not None and rate[s] >= WIN_HIGH]
        if cands:
            best = max(cands)[1]
    return {"rate": rate, "comparable": comp, "hold": best is not None, "shift": best}



# ---------------------------------------------------------------- 闸 4：上下文自己疑似读错（在错读上读文意）

CTX_DOUBT = "ctx_doubt"
CTX_DOUBT_NOTE = "邻近字与整理本相同率低（上下文疑被机器读错），在错读上读文意靠不住"
CTX_DOUBT_RATE = 0.6          # 邻字相同率低于它＝上下文存疑，不当高把握，留待审（三国志 01、02 册 3 万格回放：误拦 0.24%；史記 r62-ctx2d 错例相同率约 0.36）


def ctx_doubt_rate() -> float:
    """env ``GUJI_CTX_DOUBT_RATE``：数字＝阈值；0／off＝关。缺省 0.6。"""
    import os
    v = os.environ.get("GUJI_CTX_DOUBT_RATE", "").strip().lower()
    if v in ("0", "off", "false"):
        return 0.0
    try:
        return float(v) if v else CTX_DOUBT_RATE
    except ValueError:
        return CTX_DOUBT_RATE


def ctx_doubt(text_win: dict[int, str | None], ref_stream: list[str | None], n: int, *, w: int = WIN_W, related=None) -> dict:
    """文意盲判的上下文取自书文（机器识字＋已落字），邻字也认错时，就是在错读上读文意（史記 34 册夹注，11-14 老批 r62-ctx2d 放错 4 格）。
    偏移 0 下，窗口里每个邻字：书文是占位（□〓▣○）算存疑；书文是真字、整理本也是真字而不同（折叠后）算存疑；整理本不是真字的不计。
    → {"rate": 存疑邻字占比（可比字数不够＝None）, "bad": 存疑的相对位置, "n": 可比字数, "hold": 占比 > 1-阈值}。
    hold＝相同率（1－存疑占比）低于阈值（ctx_doubt_rate）；阈值 0＝关。可比字数不足 WIN_MIN_COMPARABLE（4）不下结论。没有整理本的书这道闸不起作用。
    ``related``：``make_related()``，同字或登记近形／同义异体对算相同，异体密集页不会误拦。"""
    thr = ctx_doubt_rate()
    best = None
    for sh in (0, -1, 1, -2, 2):          # 夹注行序与整理本可能差一两格：书文字其实对、只是错位，取各偏移里最好的一个，不算读错
        bad: list[int] = []
        tot = 0
        for j in range(-w, w + 1):
            if j == 0:
                continue
            t = text_win.get(j)
            k = n + sh + j
            r = ref_stream[k] if 0 <= k < len(ref_stream) else None
            if t is None:
                continue
            if not is_real(r) and not (t and t in _PLACEHOLDER):
                continue
            tot += 1
            if not is_real(t) or not (t == r or _fold(t) == _fold(r) or (related is not None and related(t, r))):    # related＝同字或登记的近形／同义异体对：异体写法不算存疑
                bad.append(j)
        if tot >= WIN_MIN_COMPARABLE and (best is None or len(bad) / tot < len(best[0]) / best[1]):
            best = (bad, tot, sh)
    if best is None:
        return {"rate": None, "bad": [], "n": 0, "hold": False}
    bad, tot, sh = best
    same = 1 - len(bad) / tot
    return {"rate": round(same, 2), "bad": bad, "n": tot, "shift": sh, "hold": bool(thr) and same < thr}


def ctx_doubt_noref(text_win: dict[int, str | None], *, w: int = WIN_W, untrusted=()) -> dict:
    """无参校页（ref_coverage.json 登记的 no_ref）的上下文可信度：没有整理本，「邻字和整理本相同率」不适用（坐标猜的参校字不是证据，
    拿它比会得 0.0，把正常上下文全拦掉；全上古文 001 p4–33，SGW 12-28）。改用不靠整理本的量：窗口里可信邻字（真字、且不在 ``untrusted``）占邻格总数的比例
    （占位 □〓▣○、开着待审卡的邻格、AI 级没人核的邻格都不可信）。→ 同 ``ctx_doubt`` 的 {"rate","bad","n","hold"}：rate＝可信占比，n＝可信邻字个数。
    hold＝可信邻字少于 WIN_MIN_COMPARABLE（4，GM4 12-28：页边 3 个全是 AI 字的格不放过），或可信占比低于 ``ctx_doubt_rate``。"""
    thr = ctx_doubt_rate()
    bad: list[int] = []
    tot = 0
    for j in range(-w, w + 1):
        if j == 0:
            continue
        t = text_win.get(j)
        if t is None:
            continue
        tot += 1
        if not is_real(t) or j in untrusted:
            bad.append(j)
    good = tot - len(bad)
    share = (good / tot) if tot else 0.0
    return {"rate": round(share, 2), "bad": bad, "n": good, "hold": good < WIN_MIN_COMPARABLE or (bool(thr) and share < thr)}


# ---------------------------------------------------------------- 整理本读序流（从产物包取）

def read_ref_page(root, name: str):
    """一页 align_ref 里每格的整理本字，**公共读法**（CV3 refmap／CV4 656 清单，各入口共用）：chars.align_char → coord.ref_char（非占位符）→
    备选切（``alt_cut.align_ref_alt`` 已把备选列换成 ``alt_draft`` 那份，来源记 alt_coord）。→ ({格id: (字|None, 来源)}, 读口错误|None)。
    来源：chars／coord／alt_coord／empty（页里有这格但真没有字）；读口出错整页返回 ({}, 错误)，调用方须报 read_error，不能当没有字。"""
    import json
    from pathlib import Path
    from .alt_cut import align_ref_alt, page_alt_cols
    root = Path(root)
    try:
        raw = json.loads((root / "align_ref" / name).read_text(encoding="utf-8"))
        base = raw.get("align_ref", raw) if isinstance(raw, dict) else {}
        ar = align_ref_alt(root, name, base)
    except Exception as e:  # noqa: BLE001
        return {}, f"{type(e).__name__}: {e}"[:120]
    try:
        alt = bool(page_alt_cols(root, int(name[1:5])))
    except Exception:  # noqa: BLE001
        alt = False
    out: dict[str, tuple[str | None, str]] = {}
    for c in (ar.get("chars") or []):
        if c.get("id") is not None:
            out[c["id"]] = (c.get("align_char") if is_real(c.get("align_char")) else None, "chars")
    for c in (ar.get("coord") or ar.get("alt_draft", {}).get("coord") or []):
        cid = c.get("id")
        if cid is None:
            continue
        have = out.get(cid)
        if have is None or have[0] is None:
            rc = c.get("ref_char")
            out[cid] = (rc, "alt_coord" if alt else "coord") if is_real(rc) else (None, "empty")
    for cid, v in list(out.items()):
        if v[0] is None and v[1] == "chars":
            out[cid] = (None, "empty")
    return out, None


class RefStreams:
    """按产物包（``<products>/<册>/align_ref``、``seed_admit``）取每页读序上的整理本字流，查某格的位置、整理本字（含来源）与前后邻格。
    整理本字读法统一走 ``read_ref_page``（chars→coord→备选切）。``sort_fn``＝cv 的读序函数，缺省走 ``pack.default_cv()``；
    读不到的册／页记入 ``missing``／``read_errors``，对那些格不下结论但**要报**（``ref_of`` 返回来源 read_error，邻格 ``neighbors`` 返回 None）。"""

    def __init__(self, products, sort_fn=None, pack=None):
        self.products = products
        self._sort = sort_fn
        self._pack = pack          # final_review.pack 由调用方注入（本模块不 import 它，免得拉进 import 环）
        self._vols: dict[str, dict | None] = {}
        self._refs: dict[str, dict] = {}
        self.missing: dict[str, str] = {}
        self.read_errors: dict[str, str] = {}

    def _load_vol(self, vol: str):
        if vol in self._vols:
            return self._vols[vol]
        out = None
        try:
            import glob
            import os
            pack = self._pack
            if self._sort is None:
                self._sort = pack.default_cv()[0]
            seed = pack._load_steps(self.products, vol)[0]
            refs: dict[str, tuple] = {}
            for f in glob.glob(f"{self.products}/{vol}/align_ref/p*.json"):
                m, err = read_ref_page(f"{self.products}/{vol}", os.path.basename(f))
                if err:
                    self.read_errors[f"{vol}:{os.path.basename(f)}"] = err
                refs.update(m)
            self._refs[vol] = refs
            out = {}
            for pg in sorted(seed):
                ids, chars = [], []
                for c in pack._reading(seed[pg], self._sort):
                    ids.append(c["id"])
                    chars.append((refs.get(c["id"]) or (None, "empty"))[0])
                out[pg] = (ids, chars)
        except BaseException as e:  # noqa: BLE001      SystemExit（没装 cv）也接住：这一闸降级为不比对
            self.missing[vol] = f"{type(e).__name__}: {e}"[:120]
        self._vols[vol] = out
        return out

    def locate(self, cell: str):
        """格号（册:页:列:格）→ (整理本字流, 中心位置 n)；找不到 None。"""
        vol = str(cell).split(":")[0]
        pages = self._load_vol(vol)
        if not pages:
            return None
        for _pg, (ids, refs) in pages.items():
            if cell in ids:
                return refs, ids.index(cell)
        return None

    def ref_of(self, cell: str) -> tuple[str | None, str]:
        """→ (整理本字|None, 来源)。来源 chars／coord／alt_coord／empty／read_error。读口出错（册读不到、该页读错）报 read_error，不当「没有字」。"""
        vol = str(cell).split(":")[0]
        if self._load_vol(vol) is None:
            return None, "read_error"
        try:
            if f"{vol}:p{int(str(cell).split(':')[1]):04d}.json" in self.read_errors:
                return None, "read_error"
        except ValueError:
            pass
        return self._refs.get(vol, {}).get(cell, (None, "empty"))

    def neighbors(self, cell: str) -> dict[int, str | None] | None:
        loc = self.locate(cell)
        if loc is None:
            return None
        refs, n = loc
        return {d: (refs[n + d] if 0 <= n + d < len(refs) else None) for d in OFFSETS}


# ---------------------------------------------------------------- 自动放行只留「放行字＝整理本字」（CV0 12-24，暂定）

REF_SRC_OK = ("chars", None)          # 整理本字来源：chars（机器字与整理本对得上的格）才可作放行支持；coord／alt_coord 补来的只用来拦


def _tier_cfg(strict: bool = False) -> dict:
    """config/ref_coord_tier.json。读不出：缺省记未检并返回空；``strict=True`` 直接抛（用在「读不到会变松」的地方，调用方自己走保守分支，GUJI-903）。"""
    try:
        return json.loads((Path(__file__).parent / "config" / "ref_coord_tier.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _unchecked("cand_gate.tier", "config/ref_coord_tier.json", e)
        if strict:
            raise
        return {}


def _policy_books(key: str) -> set[str]:
    """按书性质表／规则表（``book_policy``）算出这个行为为真的书（12-27 起取代 ref_coord_tier.json 里的三张书名单）。读不到表＝空（与原读 json 失败同口径）。"""
    try:
        from . import book_policy
        return set(book_policy.books_where(key))
    except (OSError, ValueError):
        return set()


def no_env_override(name: str) -> None:
    """名单类环境变量覆盖已取消（12-27）：书名单只来自书性质表＋规则表。设了就拒绝，免得静默失效。"""
    if os.environ.get(name) is not None:
        raise SystemExit(f"{name} 已取消：书名单只由 config/book_traits.json＋book_rules.json 决定（改性质表／规则表，不再用环境变量覆盖）")


def ref_only_books() -> set[str]:
    """必须只放「放行字＝整理本字」的书（WYG 名下的书目前只同意这一种，CV0 12-24 728）：不管全局开关开不开，这些书都按严。
    书性质表 ``config/book_traits.json``＋规则表 ``book_rules.json``（行为 ref.release_only_same）。"""
    no_env_override("GUJI_REF_ONLY_BOOKS")
    return _policy_books("ref.release_only_same")


def _behavior(book_id: str | None) -> dict:
    """按书性质＋规则表算出这本书的行为（book_policy.behavior）；读不到表＝全缺省（与原读 json 失败同口径）。"""
    try:
        from . import book_policy
        return book_policy.behavior(book_id)
    except (OSError, ValueError):
        from . import book_policy
        return dict(book_policy.DEFAULTS)


def _retire_ref_envs() -> None:
    from .retired_env import reject
    reject("GUJI_REF_ONLY", "书性质＋规则表（行为 ref.release_only_same；整理本同源且非独立依据的书自动适用）")
    reject("GUJI_REF_DIFF", "书性质＋规则表（行为 ref_diff.enabled，缺省开）")
    reject("GUJI_REF_EMPTY", "书性质＋规则表（行为 ref_empty.enabled，缺省关）")


def ref_only_on(book_id: str | None = None) -> bool:
    """文意自动放行只剩「放行字＝整理本字」（CV0 12-24 暂定，比用户 12-23 GUJI-869 所定更严）：由书性质推出（规则 R-ref-only-same：整理本同源且不是独立依据，现为 WYG 名下三书）；
    12-27 起取消全局开关 GUJI_REF_ONLY（设了报错）。只管 wenyi 通道新放的格；异体对照旧只按字形判。"""
    _retire_ref_envs()
    return bool(_behavior(book_id).get("ref.release_only_same"))


def coord_relaxed(book_id: str | None) -> bool:
    """coord 档按书定（CV0 12-24 694–697）：该书放宽＝放行字等于 coord 补来的整理本字也可放（alt_coord 仍一律严）。
    书性质表＋规则表（行为 coord.relaxed）。
    没给书 id、名单外的书一律严。"""
    if not book_id:
        return False
    no_env_override("GUJI_COORD_RELAX")
    return book_id in _policy_books("coord.relaxed")


_WENYI_GROUPS: list[frozenset] | None = None


def wenyi_solved_groups() -> list[frozenset]:
    """cv 登记表 ``config/near_groups/registry.json`` 里 solvers 含 ``ctx_l1`` 的组＝按文意定的字组（CV0 12-24 709）：每组的字集合（折叠后）。
    读不到登记表 → 空（不豁免，开关开着时更严，不会少拦）。"""
    global _WENYI_GROUPS
    if _WENYI_GROUPS is None:
        out: list[frozenset] = []
        try:
            from . import _cv
            p = Path(_cv.near_registry_mod.REPO) / "config" / "near_groups" / "registry.json"
            for g in json.loads(p.read_text(encoding="utf-8")).get("groups") or []:
                if "ctx_l1" in (g.get("solvers") or []):
                    out.append(frozenset(_fold(c) for c in (g.get("members") or "")))
        except Exception:  # noqa: BLE001
            out = []
        _WENYI_GROUPS = out
    return _WENYI_GROUPS


def in_wenyi_group(a: str | None, b: str | None) -> bool:
    """a、b 同在某个按文意定的字组里（不同字也算）。"""
    if not a or not b:
        return False
    fa, fb = _fold(a), _fold(b)
    return any(fa in g and fb in g for g in wenyi_solved_groups())


def in_wenyi_cand(value: str, cand) -> bool:
    """放行字与全部候选字同在某个按文意定的字组里（整理本空时用）。"""
    cs = {_fold(c) for c in cand if c and is_real(c)} | {_fold(value)}
    return len(cs) > 1 and any(cs <= g for g in wenyi_solved_groups())


def ref_diff_on(book_id: str | None = None) -> bool:
    """「字不同」档（放行字≠整理本字 → ref_differs 待审）：**缺省开**（CV0／协调者 12-24 20:10，非用户原话：抽 30 格『AI 字与整理本不同』，
    整理本对 12、AI 对约 4、同义异体 7，其余定不了）；12-27 起由行为 ref_diff.enabled 决定（缺省开，env GUJI_REF_DIFF 已取消）。文意字组内字对不归它管；已查实整理本错的字对见 ``ref_known_wrong``。"""
    _retire_ref_envs()
    return ref_only_on(book_id) or bool(_behavior(book_id).get("ref_diff.enabled"))


def ref_empty_on(book_id: str | None = None) -> bool:
    """「整理本空」档（ref_empty 待审）：**缺省关**，行为 ref_empty.enabled 开（env GUJI_REF_EMPTY 已取消；开了以后：正文大字的文意字组可放，其余字对的新批待审）。"""
    _retire_ref_envs()
    return ref_only_on(book_id) or bool(_behavior(book_id).get("ref_empty.enabled"))


def ref_known_wrong() -> dict[tuple[str, str], str]:
    """查实是整理本错的字对 {(放行字, 整理本字): 出处}（``config/ref_coord_tier.json`` 的 ``ref_known_wrong``，每条必须写出处）。
    这些对不按「字不同」拦——整理本自己错了，AI 字是对的。"""
    out = {}
    for it in _tier_cfg().get("ref_known_wrong") or []:
        if it.get("value") and it.get("ref") and it.get("source"):
            out[(it["value"], it["ref"])] = it["source"]
    return out


def ref_diff_off_books() -> frozenset:
    """关掉「字不同」档（对含义不同的字对）的书（按书配置）：书性质表＋规则表（行为 ref_diff.off_for_diff_meaning）。
    依据：用户 12-24 16:20 PST 答「『己/已』『日/曰』这类意思不同的形近字，AI 按文意很有把握、但和整理本不同时，能直接进正文吗」＝都按建议（建议：可以，拿不准的仍挂网站；
    经 ZM 转述、协调者 12-25 核定范围：只用于书文现字是空、□ 或已是该字的格；通假、异义对和同义异体照旧）。"""
    no_env_override("GUJI_REF_DIFF_OFF_BOOKS")
    return frozenset(_policy_books("ref_diff.off_for_diff_meaning"))


def ref_diff_off_for(book_id, value: str, ref: str, cur) -> bool:
    """这格「字不同」档对 (放行字, 整理本字) 要不要关：书在名单里；书文现字 ``cur`` 明确给了且是空／占位／已等于放行字（不给＝不知道＝不关）；
    这一对不是登记的同义异体，也不是通假／异义对（这两类照旧拦）。"""
    if not (book_id and str(book_id) in ref_diff_off_books()) or cur is None:
        return False
    if cur and cur != value and is_real(cur):
        return False
    if len(value) != 1 or len(ref) != 1:
        return False
    try:
        import importlib                                 # 晚绑定：ai_hold 反向依赖本模块，静态 import 会多出一个环
        registered_variant = importlib.import_module("guji_manager.ai_hold").registered_variant
        non_variant_pairs = importlib.import_module("guji_manager.near_pairs").non_variant_pairs
        if registered_variant(value, ref):               # 同义异体、通假／异义（non_variant）、读不到＝都当「是」：registered_variant 含 include_tongjia=True
            return False
        if frozenset((value, ref)) in non_variant_pairs():
            return False
    except (ImportError, AttributeError, OSError, ValueError, KeyError, TypeError) as e:     # 读不到异体登记：不放（返回 False＝不满足放行条件），并记未检（GUJI-903）
        _unchecked("cand_gate.variant_reg", "同义异体／通假登记", e)
        return False
    return True


def ref_policy_hold(value: str, ref: str | None, src: str | None = None, book_id: str | None = None, cand=None, cur=None) -> str | None:
    """三档（CV0 12-24 20:10）：
    - 「字不同」缺省开：整理本有字但≠放行字 → ref_differs，说明带两边的字（文意字组内字对、``ref_known_wrong`` 里的字对除外）；
    - 「整理本空」缺省关（行为 ref_empty.enabled 开）：整理本没有字 → ref_empty（放行字与候选同在文意字组内的除外）；
    - 全开（行为 ref.release_only_same）：另加 读口出错 → ref_read_error、字取自 coord／alt_coord → ref_coord_only（补来的字只用来拦）。"""
    if not value:
        return None
    full = ref_only_on(book_id)
    if is_real(ref) and in_wenyi_group(value, ref):
        return None                                  # 按文意定的字组（登记表 solvers 含 ctx_l1）不归本开关管（CV0 12-24 709）：放行字与整理本字同在组内
    if src == "read_error":
        return "ref_read_error：整理本字读口出错（不是真没有字），不放，进待审（暂定）" if full else None
    if not is_real(ref):
        if not ref_empty_on(book_id):
            return None
        if cand and in_wenyi_cand(value, cand):
            return None                              # 整理本空也按字组分（CV0 723/728）：放行字与候选同在文意字组内，不归本开关管，仍须过候选缺字闸等
        return "ref_empty：整理本没有字，新格先进待审（暂定，CV0 12-24）"
    if not (value == ref or _fold(value) == _fold(ref)):
        if not ref_diff_on(book_id) or (value, ref) in ref_known_wrong() or ref_diff_off_for(book_id, value, ref, cur):
            return None
        return f"ref_differs：放行字「{value}」≠整理本字「{ref}」，两边打架，进待审并带两边的字（CV0 12-24 20:10）"
    if not full:
        return None
    if src == "coord" and coord_relaxed(book_id):
        return None                                  # 该书 coord 档放宽（按书配置）；alt_coord 不放宽
    if src in ("coord", "alt_coord"):
        return f"ref_coord_only：整理本字「{ref}」取自{src}，补来的字只用来拦、不用来放行，进待审"
    return None


# ---------------------------------------------------------------- 闸 4：语料上下文模型旁证（Model 12-25）

CTX_MODEL_OPPOSE = "ctx_model_oppose"
CTX_MODEL_P = 0.99                 # 与 cv ``admit_risks.CTX_OPPOSE_P`` 同值
#: 按刻形录、上下文说了不算的字对：人裁里模型反对几乎都不成立（12-25 量：刺剌 66 格、大太 7 格、官宮 3 格人裁都照刻形）
CTX_MODEL_SHAPE_PAIRS = frozenset(frozenset(p) for p in ("刺剌", "大太", "官宮", "官宫", "侯候"))
_CTX_MODEL_TOLD = False


#: 开放字对：模型反对时才拦。首批四对（戍戌、土士、傳傅、論諭）由 CV0 定（12-26）；GM3 12-26 用已定字样本核过（人裁字 5125 格＋AI 错例 19 格，
#: 定门槛集史記／汉书／全唐文／后汉书、验证集三国志／殿本／康熙／脉经分开）：土士 143 个人裁字格误拦 0、4 个错例（殿本，实为同句重复 3 处）拦对 4；戍戌 58 格误拦 1（≥0.99）、2 个错例（史記）拦对 1；
#: 傳傅 101 格误拦 1、无错例；論諭 无样本。后两对数据既不支持也不反对，按 CV0 定开放，攒错例再核。己已巳、日曰、人入、玉王等误拦多、拦对 0，只记日志不拦。
CTX_MODEL_OPEN_PAIRS = frozenset(frozenset(p) for p in ("戍戌", "土士", "傳傅", "論諭"))      # 首批四对由 CV0 定（12-26，协调者转）


def ctx_model_gate_on() -> bool:
    """闸恒开（12-27 取消 log／all／关三态与 GUJI_CTX_MODEL_GATE 的读取）：开放字对拦，其余字对只记日志。旧变量设成「关」仍报错说明。"""
    return _waive.refuse_off("GUJI_CTX_MODEL_GATE")


def _ctx_model():
    """→ (语料模型, 可拦的字对)；装的 cv 没有这个模型、或索引没取回 → None，并在 stderr 说一次「这道没核」（没核不等于没问题）。"""
    global _CTX_MODEL_TOLD
    why = ""
    try:
        from . import _cv
        lm, pairs = _cv.ctx_ngram_mod.shared(), _cv.admit_risks_mod.ctx_oppose_pairs()
        if lm is not None:
            return lm, pairs
        why = "索引没取回，先 `guji model fetch`"
    except (ImportError, AttributeError) as e:
        why = f"装的 cv 没有这个模型（{type(e).__name__}）"
    if not _CTX_MODEL_TOLD:
        _CTX_MODEL_TOLD = True
        print(f"⚠ 语料上下文模型这道没核：{why}", file=sys.stderr)
    return None


def ctx_model_check(value: str | None, left: str | None, right: str | None, *, ruled=False) -> tuple[str | None, str | None]:
    """→ (拦的原因, 只记日志的提示)。模型 ≥0.99 把握选了同组另一个字、且该对可拦（cv ``ctx_oppose_pairs`` 里的、非按刻形录的）：
    开放字对（``CTX_MODEL_OPEN_PAIRS``）→ 拦；否则只给日志提示（调用方记进判定行，不拦）。"""
    if not value or len(value) != 1 or not (left or right) or not ctx_model_gate_on():
        return None, None
    if ruled is True:                                  # ruled＝用户裁过／人看过维持的格：不进这道闸
        return None, None
    m = _ctx_model()
    if m is None:
        return None, None
    lm, pairs = m
    for g in lm.groups_of([value]):
        o = lm.judge(g, (left or "")[-2:], (right or "")[:2])
        pair = frozenset((value, o.char))
        if o.char != value and o.p >= CTX_MODEL_P and pair in pairs and pair not in CTX_MODEL_SHAPE_PAIRS:
            if callable(ruled) and ruled():            # 惰性查：命中了才去库里看这格用户裁过没有
                return None, None
            why = f"{CTX_MODEL_OPPOSE}：别的书同样的前后文（{o.ctx}）多写「{o.char}」（把握 {o.p:.3f}），与放行字「{value}」不同，不放"
            if pair in CTX_MODEL_OPEN_PAIRS:
                return why, None
            return None, "ctx_model_log：" + why.split("：", 1)[1].replace("，不放", "（这对没开放，只记日志不拦）")
    return None, None


def ctx_model_hold(value: str | None, left: str | None, right: str | None, *, ruled=False) -> str | None:
    """AI 文意定的字，语料上下文模型（cv 4b ``context_layered`` 同一份索引）以 ≥0.99 的把握选了同组另一个字、且是开放字对 → 不放、留待审。
    **只拦不放、不改字**；其他字对只记日志（见 ``ctx_model_check``）。``left``／``right``：本格前后的字（阅读顺序，不含本格）。
    依据（12-26 GM3）：见 ``CTX_MODEL_OPEN_PAIRS`` 注释；GM4 12-26 约 9,800 格拦 16 格、2 格真可疑（戍／戌）、14 格维持现字（多为误拦）。"""
    return ctx_model_check(value, left, right, ruled=ruled)[0]


def _is_user_ruling(r: dict) -> bool:
    """库里这一行算不算「用户裁定」：没作废；用户本人（含已认定的号）或会员票；level=human 且不是别的匿名号。
    读者票、匿名号的票（level=reader 或 by=anon:非本人）不算；书线会话代登的也不该算（本来就不该是 human）。"""
    from .voter import is_member, is_owner_by
    if str(r.get("status") or "") == "void" or str(r.get("batch") or "").startswith("revert-"):
        return False
    if r.get("level") not in ("human", "reader"):
        return False
    by = str(r.get("by") or "").strip()
    if is_owner_by(by):
        return True
    tag, _, rest = by.partition(":")
    if tag == "member" and is_member(rest):
        return True
    if tag == "anon" or r.get("level") == "reader":
        return False
    return r.get("level") == "human" and bool(by)          # 其余 human 行（如 H-user 批、editor 级）照旧算


_SEEN_KEEP: dict = {}


def seen_keep(ws: str | None, vol, u, char: str | None) -> bool:
    """「已看过，维持现字」记录（不是人裁，不标 human）：书线会话逐格看过、决定留现字的格。manager 自带
    ``data/seen_keep/<ws>/seen_keep.tsv``（册、u、现字、看的人、依据、日期）。同一（ws,册,u）且要落的字＝记录里的现字才放过；
    现字变了（要落别的字）就失效、照常拦。只用于文意模型闸这类「文意相反」闸，不顶替人裁，不进其它闸。"""
    if not ws or u is None or vol is None or not char:
        return False
    if ws not in _SEEN_KEEP:
        d = {}
        f = Path(__file__).parent / "data" / "seen_keep" / ws / "seen_keep.tsv"
        if f.exists():
            for ln in f.read_text(encoding="utf-8").splitlines()[1:]:
                p = ln.split("\t")
                if len(p) >= 3 and p[1].strip().isdigit():
                    d[((p[0].strip().lstrip("0") or "0"), int(p[1]))] = p[2].strip()
        _SEEN_KEEP[ws] = d
    return _SEEN_KEEP[ws].get(((str(vol).strip().lstrip("0") or "0"), int(u))) == char


def ever_human_or_reader(ws: str, vol, u) -> bool:
    """这格（书＋册＋u）中心库里**任何时候**有没有过人裁或读者票（level=human／reader，没作废、不是 revert- 批）。
    和 ``user_ruled`` 同一读口（DecisionsClient.list_page＋册号各种写法），区别：读者票、匿名号的票也算（AI 不盖它们），
    且查不到库就抛错、不当没有（调用方拦下，GM4 12-28：finish 的 AI 钉不能把先到的人裁顶掉）。"""
    from .decisions_client import DecisionsClient
    from .feedback.levels import SEED_SOURCES
    from .review.cands_human import book_spellings
    c = DecisionsClient()
    for b in book_spellings(vol):
        rows, _ = c.list_page(ws, book=b, u=int(u))
        for r in rows:
            if str(r.get("batch") or "").startswith("revert-"):      # 已撤的行 Worker 是硬删（decision/void），list 里本来就没有，不用再判状态
                continue
            if r.get("source") in SEED_SOURCES:      # 冷启动种子不算人裁（用户 12-10：不压 AI 文意判字）
                continue
            if r.get("level") in ("human", "reader"):
                return True
    return False


def ever_ruled_block(ws: str, row: dict, check=None) -> str | None:
    """这格任何时候有过人裁或读者票就挡（不管最新一条是不是 AI 钉；AI 钉只对自己的重判让位，人裁不让）。
    查库出错＝挡（不当没有）。``check`` 供测试替换，缺省用 cand_gate.ever_human_or_reader（按书＋册＋u）。"""
    if row.get("u") is None or row.get("vol") is None:
        return None
    fn = check or ever_human_or_reader
    try:
        hit = fn(ws, row["vol"], row["u"])
    except Exception as e:  # noqa: BLE001
        return f"SKIP 查不到这格有没有人裁（{type(e).__name__}），不写"
    return "SKIP 这格先有过人裁／读者票" if hit else None


_DEFECT_KINDS = frozenset({"seg_defect", "figure", "not_a_char", "damaged", "unrec"})


def is_owner_or_defect_vote(r: dict, owner_ids: set[str] | frozenset[str] = frozenset()) -> bool:
    """判定一条未确认／已确认的读者或人裁记录是否属「硬冲突票」：
    - 缺陷／非字类（seg_defect、figure、not_a_char、damaged、unrec）；
    - 或投票人在 ``owner_ids`` 内（含 ``confirmed=0`` 的未确认票）；
    - 或 ``extra._vote.role`` 属于 reviewer／editor／admin（特权角色投票，即使未 confirmed）。"""
    if not isinstance(r, dict):
        return False
    if r.get("level") not in ("human", "reader"):
        return False
    if str(r.get("batch") or "").startswith("revert-"):
        return False
    if r.get("kind") in _DEFECT_KINDS:
        return True
    by = str(r.get("submittedBy") or r.get("submitted_by") or r.get("by") or "")
    if owner_ids and any(oid and oid in by for oid in owner_ids):
        return True
    ex = r.get("extra") if isinstance(r.get("extra"), dict) else {}
    vote = ex.get("_vote") if isinstance(ex.get("_vote"), dict) else {}
    if str(vote.get("role") or "").lower() in ("reviewer", "editor", "admin"):
        return True
    return False


def owner_conflict_block(rows: list[dict], *, owner_ids: set[str] | frozenset[str] = frozenset()) -> str | None:
    """若这格已有本人票（含未 confirmed）、特权角色票或缺陷类票，返回阻断原因；否则 None。"""
    for r in rows or ():
        if is_owner_or_defect_vote(r, owner_ids=owner_ids):
            who = r.get("submittedBy") or r.get("submitted_by") or r.get("by") or "?"
            return f"SKIP 本人／特权／缺陷票硬冲突（{r.get('level')}/{r.get('kind')} by={who} confirmed={r.get('confirmed')}）"
    return None


def ruled_cell(ws: str | None, vol, u, char: str | None) -> bool:
    """文意模型闸放过这格：用户裁过（库里真有）或书线已看过维持现字且要落的字就是那个现字。"""
    return seen_keep(ws, vol, u, char) or user_ruled(ws, vol, u)


_RULED_CACHE: dict = {}
_RULED_TOLD = False


def user_ruled(ws: str | None, vol, u) -> bool:
    """这格（册＋u）中心库里有没有用户裁过的记录（level=human／reader 的任何决定：定字、维持现字、切坏、认不出……）。
    没有来源的包内假「人裁」标记不算（只认库里真有的事件）。查不到库＝False（宁可拦，并在 stderr 说一次）。按（ws, 册, u）缓存。"""
    global _RULED_TOLD
    if not ws or u is None or vol is None:
        return False
    key = (ws, str(vol).lstrip("0") or "0", int(u))
    if key in _RULED_CACHE:
        return _RULED_CACHE[key]
    try:
        from .decisions_client import DecisionsClient
        from .review.cands_human import book_spellings
        c = DecisionsClient()
        hit = False
        for b in book_spellings(vol):
            rows, _ = c.list_page(ws, book=b, u=int(u))
            if any(_is_user_ruling(r) for r in rows):
                hit = True
                break
        _RULED_CACHE[key] = hit
        return hit
    except Exception as e:  # noqa: BLE001
        if not _RULED_TOLD:
            _RULED_TOLD = True
            print(f"⚠ 查不到中心库里这格用户裁过没有（{type(e).__name__}: {str(e)[:100]}）：文意模型闸这一项按没裁过算", file=sys.stderr)
        return False


def ctx_model_unchecked(value: str | None, around: tuple | None) -> str | None:
    """这格的语料上下文模型这道**没核**的原因（核了返回 None）：闸关着不算没核；无前后文、装的 cv 没有模型／索引没取回 → 返回原因。
    ``ctx_model_hold`` 没核时静默放过，调用方用它在判定行里留记录，事后才查得出哪些格没过这道闸（GM3 12-26）。"""
    if not value or len(value) != 1 or not ctx_model_gate_on():
        return None
    if not around or not (around[0] or around[1]):
        return "ctx_model_unchecked：这格没有前后文"
    if _ctx_model() is None:
        return "ctx_model_unchecked：模型或索引没装（先 guji model fetch）"
    return None


def check_cell(*, value=None, ref=None, lib1=None, cand=None, nbr=None, related=None, ref_src=None, policy=False, book_id=None, cur=None,
               around: tuple | None = None, ruled=False) -> str | None:
    """放行字落定前对一格的候选＋邻格闸合并入口；→ 不放原因（含原因码开头），过了 None。value 为 None 时不核（出题阶段用别的函数）。
    ``policy=True`` 再核「只放放行字＝整理本字」（wenyi 通道的 gate／写入闸传 True）；``ref_src``＝整理本字来源（chars／coord／alt_coord／empty／read_error）。
    ``around``＝(前文, 后文)：给了就再核语料上下文模型（``ctx_model_hold``）。"""
    if value:
        why = ref_missing_hold(value, ref, cand)
        if why:
            return why
        if policy:
            why = ref_policy_hold(value, ref, ref_src, book_id, cand, cur)
            if why:
                return why
        if nbr and neighbor_gate_on():
            _rel = related or make_related()
            if getattr(_rel, "degraded", None):     # 异体／近形登记没读全：邻格错位闸判不了，不放（进待审），不能因 related 变窄而少拦（协调者 12-28）
                return f"{NEIGHBOR_SHIFT}：未检（{'、'.join(_rel.degraded)}读不出，判不了邻格错位），不放"
            hold, hits = neighbor_shift_hold(value, ref, lib1, nbr, _rel)
            if hold:
                return f"{NEIGHBOR_SHIFT}：{MISALIGN_NOTE}（放行字「{value}」等于邻格{hits}的整理本字，不是本格的），不放"
        if around:
            return ctx_model_hold(value, *around, ruled=ruled)
    return None


# ---- AI 级文意不改书文已有字（CV0 12-24 21:17Z；GM2 9f5f8e63 的总闸，GM3 补例外与单列表） ----

_MIXED_GROUPS: list[frozenset] | None = None
_MIXED_OVERRIDES: list[dict] = []
_BOOK_MIXED: list = []


def mixed_groups(book: str | None = None) -> list[frozenset]:
    """混用字组登记表 cv ``config/near_groups/wenyi.json`` 里 ``wenyi_kind=mixed`` 且 layer=global 的组（只按文意判、AI 不看图；
    现登记：己已巳、日曰、千干、戍戌、汨汩、冑胄、天夭；各组用户出处见该文件每组 why）。``wenyi_kind=partial``（未末）不算。
    按书覆盖（顶层 overrides，``book`` 是书名，如全唐文日曰＝partial）：``book`` 字串里含该书名就按覆盖改（wenyi_kind 改了或 drop）。
    ``config/ref_coord_tier.json`` 的 ``keep_exempt_drop`` 列组名可临时撤豁免。读不到登记表→空（不豁免、更严）。"""
    global _MIXED_GROUPS, _MIXED_OVERRIDES, _BOOK_MIXED
    if book:                                    # 调用方常传书 id（land-web 的 ws）：先换成登记表里的书名，否则按书覆盖（全唐文日曰＝partial）对 id 不生效（GM2 12-24）
        try:
            import importlib
            book = importlib.import_module("guji_manager.collect").WENYI_BOOK_NAMES.get(book, book)    # 晚绑定：免得 cand_gate 并进 collect 的老 import 环
        except Exception:  # noqa: BLE001
            pass
    if _MIXED_GROUPS is None:
        out: list[tuple[str, frozenset]] = []
        ov: list[dict] = []
        bk: list[tuple[str, frozenset]] = []
        try:
            from . import _cv
            p = Path(_cv.near_registry_mod.REPO) / "config" / "near_groups" / "wenyi.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            drop = set(_tier_cfg(strict=True).get("keep_exempt_drop") or [])      # 读不到就整个走下面的 except：不豁免（更严）；缺省空表会让被撤的豁免复活（变松）
            for gid, g in (doc.get("groups") or {}).items():
                if g.get("wenyi_kind") == "mixed" and g.get("layer", "global") == "global" and gid not in drop:
                    out.append((gid, frozenset(_fold(c) for c in g.get("chars") or [])))
            ov = [o for o in (doc.get("overrides") or []) if o.get("book")]
            for gid, g in (doc.get("groups") or {}).items():       # 书级混用字组（layer=book，如殿本士土）：只对 book 字段里的书生效
                if g.get("wenyi_kind") == "mixed" and g.get("layer") == "book" and g.get("book") and gid not in drop:
                    bk.append((str(g["book"]), frozenset(_fold(c) for c in g.get("chars") or [])))
        except (ImportError, AttributeError, OSError, ValueError, KeyError, TypeError) as e:     # 读不到登记／撤豁免表＝不豁免（更严），记未检
            _unchecked("cand_gate.mixed_groups", "wenyi 混用字组登记／ref_coord_tier", e)
            out, ov, bk = [], [], []
        try:                                          # 保底：旧版／缺文件的 cv 登记没有书级组时也不放（与 cv 取并集，只会更严）
            floor = json.loads((Path(__file__).parent / "config" / "book_mixed_floor.json").read_text(encoding="utf-8"))
            have = {(bn, g) for bn, g in bk}
            for g in floor.get("groups") or []:
                t = (str(g["book"]), frozenset(_fold(c) for c in g["chars"]))
                if t not in have:
                    bk.append(t)
        except Exception:  # noqa: BLE001
            pass
        _MIXED_GROUPS = out
        _MIXED_OVERRIDES = ov
        _BOOK_MIXED = bk
    if _MIXED_GROUPS and _MIXED_GROUPS and isinstance(_MIXED_GROUPS[0], tuple):
        names = {o["group"] for o in _MIXED_OVERRIDES if o.get("book") and str(o["book"]) in str(book or "") and (o.get("drop") or o.get("wenyi_kind", "mixed") != "mixed")}
        return [g for gid, g in _MIXED_GROUPS if gid not in names] + _book_mixed(book)
    return list(_MIXED_GROUPS)  # 测试直接塞进来的纯 frozenset 列表


def book_floor_missing() -> list[str]:
    """保底表（config/book_mixed_floor.json）里、当前 cv 登记找不到的书级组 id：说明 cv 太旧或登记被改。
    cv 登记仍是真源，保底表只补不删；本函数只报，不改闸行为（一致性检查，GM4 12-28）。读不到 cv 登记＝全部算缺。"""
    try:
        floor = json.loads((Path(__file__).parent / "config" / "book_mixed_floor.json").read_text(encoding="utf-8")).get("groups") or []
    except (OSError, ValueError, AttributeError, TypeError) as e:
        _unchecked("cand_gate.book_floor", "config/book_mixed_floor.json", e)
        return []
    try:
        from . import _cv
        doc = json.loads((Path(_cv.near_registry_mod.REPO) / "config" / "near_groups" / "wenyi.json").read_text(encoding="utf-8"))
        have = {(str(g.get("book")), frozenset(_fold(c) for c in g.get("chars") or []))
                for g in (doc.get("groups") or {}).values() if g.get("wenyi_kind") == "mixed" and g.get("layer") == "book"}
    except Exception:  # noqa: BLE001
        have = set()
    return [str(g.get("id")) for g in floor if (str(g["book"]), frozenset(_fold(c) for c in g["chars"])) not in have]


def partial_pair(a: str, b: str, book: str | None = None) -> bool:
    """a、b 同在登记表「部分混用」字组（wenyi_kind=partial：全局的未末；按书覆盖成 partial 的，如全唐文日曰）。
    partial 刻形只「有一点区分度」，走字组模型＋文意，不能凭整理本／机器首选同字放（GM2/总管 12-28 从严）。book 取不到＝所有按书覆盖都算（从严）。"""
    mixed_groups(book)                                   # 确保登记表已读入
    try:
        if book:
            import importlib
            book = importlib.import_module("guji_manager.collect").WENYI_BOOK_NAMES.get(book, book)
        p = Path(__import__("guji_manager._cv", fromlist=["x"]).near_registry_mod.REPO) / "config" / "near_groups" / "wenyi.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  读不到登记表：按部分混用（从严）
        return True
    fa, fb = _fold(a), _fold(b)
    groups = doc.get("groups") or {}
    ov = [o for o in (doc.get("overrides") or []) if o.get("book") and not o.get("drop") and o.get("wenyi_kind") == "partial"]
    gids = {gid for gid, g in groups.items() if g.get("wenyi_kind") == "partial" and g.get("layer", "global") == "global"}
    gids |= {o["group"] for o in ov if not book or str(o["book"]) in str(book)}
    return any(fa in {_fold(c) for c in groups[gid].get("chars") or []} and fb in {_fold(c) for c in groups[gid].get("chars") or []}
               for gid in gids if gid in groups)


def payload_book(p: dict | None) -> str | None:
    """事件载荷里「是哪本书」：ws／book_id（书的工作区 id）优先，其次 book 但册号（1～3 位数字）不算书。取不到＝None。
    全仓判书级混用字组统一用这一个函数（GM4 12-28：glyph_wenyi_problem 读 p["book"]，常是册号，殿本士土带 ws 时反而放过）。"""
    import re as _re
    p = p or {}
    for k in ("ws", "book_id", "book"):
        v = p.get(k)
        if v and not _re.fullmatch(r"\d{1,3}", str(v).strip()):
            return str(v)
    return None


def mixed_groups_for(p: dict | None) -> list[frozenset]:
    """载荷对应的混用字组：全局组＋这本书的书级组；取不到书**从严**（任何书的书级组都算）。"""
    bk = payload_book(p)
    groups = list(mixed_groups(bk))
    if not bk:
        groups += [g for _bn, g in (_BOOK_MIXED or [])]
    return groups


def _book_mixed(book: str | None) -> list[frozenset]:
    """书级混用字组（layer=book）：书名（登记里的 book 字段）出现在传入的书名里才算；没传书＝不算（别的书、没传书都不变）。"""
    if not book:
        return []
    return [g for bn, g in (_BOOK_MIXED or []) if bn in str(book)]


def keep_existing_exempt(cur: str | None, new: str | None, same=None, book: str | None = None) -> bool:
    """AI 字改书文已有字时不拦的情形：两字码位归一后同字（``same``）；或同在登记表按文意定的字组里（混用字组只按文意判，己已巳等）。"""
    if not cur or not new:
        return False
    if cur == new or (same is not None and same(cur, new)):
        return True
    fa, fb = _fold(cur), _fold(new)
    return any(fa in g and fb in g for g in mixed_groups(book))


def suspect_log(rows, path=None) -> None:
    """「疑刻本异文」单列表（追加）：时间、册、格、u、现字、AI 字、路径、字形库首位、首位是不是现字、分差。
    库首位与分差取自事件载荷（pj 的 lib1／lib_top、lib_gap）；载荷没带就留空，不凭印象补。写不进去不报错。"""
    import datetime as dt
    path = Path(path or os.environ.get("GUJI_SUSPECT_LOG") or (Path.home() / ".guji" / "疑刻本异文.tsv"))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with path.open("a", encoding="utf-8") as f:
            if new:
                f.write("时间\t册\t格\tu\t现字\tAI字\t路径\t库首位\t库首位是现字\t分差\n")
            ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for r in rows:
                f.write(ts + "\t" + "\t".join(str(x) for x in r) + "\n")
    except OSError:
        pass


def lib_top_info(pj, cur: str | None, same=None) -> tuple[str, str, str]:
    """(库首位字, 是不是现字 是／否／空, 分差) 取自载荷；没有就三个空串。"""
    if isinstance(pj, str):
        try:
            pj = json.loads(pj)
        except ValueError:
            pj = None
    if not isinstance(pj, dict):
        return "", "", ""
    top = pj.get("lib1") or pj.get("lib_top") or ""
    if isinstance(top, (list, tuple)):
        top = top[0] if top else ""
    gap = pj.get("lib_gap")
    top = str(top or "")
    isc = "" if not top or not cur else ("是" if (top == cur or (same and same(top, cur))) else "否")
    return top, isc, "" if gap is None else str(gap)
