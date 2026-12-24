"""AI 文意判字的「候选与对位」闸（GM3 12-24，起因：CV3 查出汉书 46 格、后汉书 16 格、三国志 9 格的文意放行，正确字根本不在候选里，
三票一致也会一致地错；CV4 查出另一类：出题时书文窗口与整理本差了一两格，AI 读的是邻格的上下文，答出邻格字）。

三道闸，**全部只拦不放**，转待审，所有书、所有 AI 文意放行通道（wenyi-batch、near-wenyi、majority、写入一致闸）共用这一个文件：

1. ``ref_missing_hold``：整理本字（参校字）不在候选里、放行字又不等于整理本字 → 不放（原因码 ``ref_not_in_cand``）。
   库首位不在候选里不另拦，只在出题时补进候选（``wenyi_batch.merge_extra_cand``，CV3 D 方案：原候选＋整理本字＋库首位＋登记组＋無字）。
2. ``neighbor_shift_hold``（邻格错位闸，CV4）：放行字既不近本格整理本字、也不近库首位，却等于读序上前后 1–3 格的整理本字 → 不放。
3. ``window_shift``（出题前窗口比对闸，CV4）：书文窗口与整理本窗口逐字比，偏 0 格相同率低（<30%）、偏 ±1／±2 格相同率高（≥70%）→ 不送判。
   两条的原因码都是 ``neighbor_shift``，说明一律写「书文与整理本对位不一致」（不写「书文错位」：错的是格号标签还是书文，CV4 另有结论）。

参考实现与用例：ai-team domain/CV/CV4/错位查-1224/neighbor_shift.py、用例.tsv（68 例）；domain/CV/CV4/文意选项补全-1224/options.py。
"""
from __future__ import annotations

import itertools
from typing import Callable

REF_NOT_IN_CAND = "ref_not_in_cand"
NEIGHBOR_SHIFT = "neighbor_shift"
MISALIGN_NOTE = "书文与整理本对位不一致"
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

def make_related(extra_groups=()) -> Callable[[str, str], bool]:
    """``related(a, b)``：同字，或同在登记近形组／同义异体并集里的一对。读不到登记表时只认同字（更严：不会因此少拦）。
    ``extra_groups``：额外的字组（每组一串字），测试和调用方可补。"""
    pairs: set = set()
    groups: list[list[str]] = [list(g) for g in extra_groups]
    try:
        from .near_pairs import registry_variant_pairs
        pairs |= set(registry_variant_pairs())
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import _cv
        for t in ("near", "variant"):
            groups += [list(g.chars) for g in _cv.near_registry_mod.load().by_type(t)]
    except Exception:  # noqa: BLE001
        pass
    try:
        from .review_pages import wenyi
        groups += [list(v) for v in wenyi.groups().values()]
    except Exception:  # noqa: BLE001
        pass
    for g in groups:
        for a, b in itertools.combinations(sorted(set(g)), 2):
            pairs.add(frozenset((a, b)))
    return lambda a, b: a == b or frozenset((a, b)) in pairs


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


# ---------------------------------------------------------------- 整理本读序流（从产物包取）

class RefStreams:
    """按产物包（``<products>/<册>/align_ref``、``seed_admit``）取每页读序上的整理本字流，查某格的位置与前后邻格。
    ``sort_fn``＝cv 的读序函数，缺省走 ``final_review.pack.default_cv()``；产物读不到的册记入 ``missing``，对那些格不下结论（不拦也不放过：
    调用方把「没比对」记进批记录）。"""

    def __init__(self, products, sort_fn=None, pack=None):
        self.products = products
        self._pack = pack          # final_review.pack 由调用方注入（本模块不 import 它，免得拉进 import 环）
        self._sort = sort_fn
        self._pages: dict[tuple[str, int], tuple[list, dict]] = {}
        self._vols: dict[str, dict] = {}
        self.missing: dict[str, str] = {}

    def _load_vol(self, vol: str):
        if vol in self._vols:
            return self._vols[vol]
        out = None
        try:
            pack = self._pack
            if self._sort is None:
                self._sort = pack.default_cv()[0]
            seed, align, _, _ = pack._load_steps(self.products, vol)
            out = {}
            for pg in sorted(seed):
                ids, refs = [], []
                for c in pack._reading(seed[pg], self._sort):
                    ids.append(c["id"])
                    a = (align.get(c["id"]) or {}).get("align_char")
                    refs.append(a if is_real(a) else None)
                out[pg] = (ids, refs)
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

    def neighbors(self, cell: str) -> dict[int, str | None] | None:
        loc = self.locate(cell)
        if loc is None:
            return None
        refs, n = loc
        return {d: (refs[n + d] if 0 <= n + d < len(refs) else None) for d in OFFSETS}


def check_cell(*, value=None, ref=None, lib1=None, cand=None, nbr=None, related=None) -> str | None:
    """放行字落定前对一格的候选＋邻格闸合并入口；→ 不放原因（含原因码开头），过了 None。value 为 None 时不核（出题阶段用别的函数）。"""
    if value:
        why = ref_missing_hold(value, ref, cand)
        if why:
            return why
        if nbr and neighbor_gate_on():
            hold, hits = neighbor_shift_hold(value, ref, lib1, nbr, related or make_related())
            if hold:
                return f"{NEIGHBOR_SHIFT}：{MISALIGN_NOTE}（放行字「{value}」等于邻格{hits}的整理本字，不是本格的），不放"
    return None
