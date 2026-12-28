"""AI 级放行事件的 basis 登记表与载荷核值（GM3 12-28，总管定口径；GM4【1717】文意 basis 绕闸）。

旧闸只认 ``basis`` 以 wenyi 开头的事件要带 ref／machine 载荷，basis 写成中文自由文本的整个绕过；载荷也只查键在不在。
这里：① level=ai 的 confirm 事件，basis 必须是 ``config/ai_basis.json`` 登记过的代码，认不出就算「未登记」；
② 登记过的代码按表核必带载荷、核值（单字、非占位、和放行字对得上）；③ ``mode``＝warn 只记录不拦（先回放、通知书线改写法），enforce 才拒写。
自由说明放 ``basis_note``／``note``，不放 ``basis``。人裁、会员票不走这里（调用方已只放 level=ai）。叶子模块，不导入 release_write_guard。"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path

CFG = Path(__file__).parent / "config" / "ai_basis.json"
_SRC = re.compile(r"[/\\]|\.(?:tsv|png|jpe?g|md|json|pdf|txt)\b|cmsg_\w+|evt_\w+|GUJI-\d+", re.I)


@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(CFG.read_text(encoding="utf-8"))


def mode(today: date | None = None) -> str:
    """enforce／warn，只看配置表（不加环境开关）。warn_until 是目标转拦日：到期**不自动转拦**（会把一整条线停掉），
    只把警告升级（日志标「已过转拦日」，每日监控报条数）；转拦由新版本把 mode 改成 enforce（总管 12-28）。"""
    return table().get("mode", "enforce")


def overdue(today: date | None = None) -> bool:
    t = table()
    return t.get("mode") == "warn" and bool(t.get("warn_until")) and (today or date.today()).isoformat() > t["warn_until"]


def code_of(basis) -> str | None:
    """basis → 登记表里的代码键（带 * 的是前缀）；认不出 → None。"""
    b = str(basis or "")
    if not b:
        return None
    codes = table()["codes"]
    if b in codes:
        return b
    for k in codes:
        if k.endswith("*") and b.startswith(k[:-1]):
            return k
    return None


def _one(v) -> bool:
    if not isinstance(v, str) or len(v) != 1:
        return False
    o = ord(v)
    return not (v in "〓□▣" or 0xE000 <= o <= 0xF8FF or o >= 0xF0000)


def basis_problem(p: dict) -> str | None:
    """→ 不过的原因（中文）；过 None。只看 level=ai 的 confirm（别的返回 None）。no_cand_ok 与 ai_nochar 类照旧豁免载荷。"""
    if p.get("level") != "ai" or p.get("v") != "confirm":
        return None
    b = p.get("basis")
    code = code_of(b)
    if code is None:
        hint = ""
        bc = p.get("basis_class")
        if bc in table().get("旧自由文本_basis_class映射", {}):
            hint = f"；按 basis_class「{bc}」应写 basis=\"{table()['旧自由文本_basis_class映射'][bc]}\"，说明放 basis_note"
        shown = "（空）" if not b else ("（中文自由文本）" if re.search(r"[\u4e00-\u9fff]", str(b)) else f"「{b}」")
        return f"AI 放行事件的 basis 必须是登记过的类别，认不出{shown}{hint}；自由说明请放 basis_note／note"
    ch, ref = p.get("shape"), p.get("ref")
    mach = p.get("machine") if "machine" in p else p.get("lib1")
    if code in ("wenyi*", "glyph_wenyi") and not p.get("no_cand_ok"):
        if not _one(ref):
            return f"{b} 的 ref（整理本字）要是单个真字，现在是 {ref!r}"
        if not _one(mach) and not _one(p.get("lib1")):
            return f"{b} 的 machine／lib1（机器首选）要是单个真字，现在是 {mach!r}"
    elif code == "ref_same":
        if not (_one(ref) and ref == ch):
            return f"ref_same 要求 ref（{ref!r}）是单字且等于放行字「{ch}」"
        return _pair_problem(p, code, ch, ref, mach)
    elif code == "machine_same":
        if not (_one(mach) and mach == ch):
            return f"machine_same 要求 machine（{mach!r}）是单字且等于放行字「{ch}」"
        return _pair_problem(p, code, ch, ref, mach)
    elif code == "revert":
        r = p.get("revert_of")
        if not (isinstance(r, list) and r and all(isinstance(x, str) and x for x in r)):
            return "revert 要带 revert_of（被撤的事件号列表）"
        if not str(p.get("revert_reason") or "").strip():
            return "revert 要带 revert_reason（撤回理由）"
    elif code == "align_ref_same":
        if not _one(ref):
            return f"align_ref_same 的 ref 要是单个真字，现在是 {ref!r}"
    elif code in ("book_fixed", "measure", "supplement_wenyi"):
        if not str(p.get("basis_note") or "").strip():
            return f"{b} 要有 basis_note（说明）"
    elif code == "user_rule":
        if not _SRC.search(str(p.get("basis_note") or "")):
            return "user_rule 的 basis_note 要含原话出处（路径／cmsg／evt／GUJI 号）"
    return None


_WARNED = [0]      # 本进程里警告档记了多少条（可读 ai_basis._WARNED[0] 汇总）


def gate(p: dict, *, where: str = "") -> str | None:
    """check_event 里调的入口：warn 档只往 stderr 记一行、返回 None；enforce 档返回原因。"""
    why = basis_problem(p)
    if not why:
        return None
    if mode() == "enforce":
        return why
    _WARNED[0] += 1
    if _WARNED[0] <= 20:                      # 批量写时别刷屏：只打前 20 条，其余只计数
        print(f"⚠️  [ai_basis·警告档{'·已过转拦日，请尽快改' if overdue() else '，将来会拒写'}] {where} {why}" + ("（此后只计数，不再逐条打印）" if _WARNED[0] == 20 else ""), file=sys.stderr)
    return None


def supplement_code(basis_class: str) -> str:
    """补依据命令（basis_supplement）写事件时，basis_class → 登记代码（说明文字放 basis_note，不放 basis）。"""
    return table()["补依据_basis_class映射"][basis_class]


PAIR_KINDS = ("形近异义", "同义异体", "通假", "混用", "部分混用", "无异字", "其他")
_RANK = ("混用", "部分混用", "同义异体", "通假", "其他", "形近异义", "无异字")      # 一格有多个异字时取最差的


@lru_cache(maxsize=1)
def _registry_pairs() -> frozenset:
    """登记表（near_registry v2.json）里所有字对（各 class）。读不到抛错。"""
    from ._cv import near_registry_mod
    out = set()
    for g in json.loads(Path(near_registry_mod.DEFAULT_PATH).read_text(encoding="utf-8"))["groups"].values():
        for k in (g.get("pairs") or {}):
            if len(k) == 2:
                out.add(frozenset(k))
    return frozenset(out)


def _is_mixed(a: str, b: str, book=None) -> bool:
    """混用字组（只按文意）：全局组＋**书级组**（cv wenyi.json layer=book，如殿本士土）。书传了就按这本书；没传（载荷没带 ws／book_id）从严——
    任何书的书级组都算（宁拦不放）。之前只调 near_pairs._mixed，它不带书，书级组全漏（GM3 12-28，ZM 反证士土）。"""
    import importlib
    cg = importlib.import_module("guji_manager.cand_gate")
    try:
        if cg.keep_existing_exempt(a, b, book=book):
            return True
        if not book:
            cg.mixed_groups(None)                     # 确保登记表已读入
            fa, fb = cg._fold(a), cg._fold(b)
            return any(fa in g and fb in g for _bn, g in (cg._BOOK_MIXED or []))
    except Exception:  # noqa: BLE001  登记表读不到：按混用（从严）
        return True
    return False


def _is_partial(a: str, b: str, book=None) -> bool:
    """部分混用字组（未末；全唐文日曰）：刻形只有一点区分度，ref_same／machine_same 不能放，走字组模型＋文意通道。"""
    import importlib
    try:
        return importlib.import_module("guji_manager.cand_gate").partial_pair(a, b, book)
    except Exception:  # noqa: BLE001
        return True


CAND_DELTA = 0.01      # 候选分数与决定字分数相差在此以内才算「有竞争」（GM2 12-28 回放：前 4 全算过拦 12–13%；δ=0.01 约 1–3%）


def relevant_cands(shape: str, cand, scores: dict | None = None, book=None) -> str:
    """候选里哪些异字算「有竞争」：要有 ``cand_scores``（{字:分数}），分数 ≥ 决定字分数−δ 才算；没有分数一律不算（调用方另行处理「缺分数」，
    不用前 N 位兜底：GM2 回放前 2 位多拦 6–8%、测不出收益）。只给 ref_same／machine_same 的 pair_kind 用；整理本字、机器首选不走这里。
    （补 □ 的候选异体拦 12-28 撤回：数据上只见代价不见收益，GM2 回放脉经多拦 21 格全对。）"""
    cand = cand if isinstance(cand, str) else "".join(cand or "")
    mixed = "".join(c for c in cand if c != shape and _one(c) and (_is_mixed(shape, c, book) or _is_partial(shape, c, book)))   # 混用字组（己已巳、日曰…）与部分混用字组（未末、全唐文日曰）：不论分数都算，ref_same 不能放
    if isinstance(scores, dict) and shape in scores:
        try:
            t = float(scores[shape]) - CAND_DELTA
            return mixed + "".join(c for c in cand if c != shape and c in scores and float(scores[c]) >= t and c not in mixed)
        except (TypeError, ValueError):
            pass
    return mixed


def pair_kind(shape: str, cands, book=None) -> str:
    """放行字 shape 对其余候选字（cands：字符串或可迭代，含整理本字／机器首选）的字对类型：写入端算、闸按登记表复算。
    混用＝混用字组（只按文意）；同义异体＝与异体闸同一判定 ``ai_hold.registered_variant(include_tongjia=False)``（cv 异体关系、登记表 variant、简繁、
    cv 五对，GM2 12-28：只查 class=same 漏了 補𥙷、後后、還还、體体、熱热 等 19 格）；通假＝通假／异义表（被彼、薑姜…，不是同义异体，也**不放**：
    按规矩留待审）；形近异义＝登记表里有或易混；其余有异字＝其他；没有异字＝无异字。"""
    import importlib        # 晚绑定：ai_hold 反过来 import 闸，直接 import 会成环（test_import_cycles）
    H = importlib.import_module("guji_manager.ai_hold")
    from .near_pairs import non_variant_pairs
    others = {c for c in (cands or "") if _one(c) and c != shape}
    if not others:
        return "无异字"
    tj, reg = non_variant_pairs(), _registry_pairs()
    kinds = set()
    for o in others:
        pr = frozenset((shape, o))
        if _is_mixed(shape, o, book):
            kinds.add("混用")
        elif _is_partial(shape, o, book):
            kinds.add("部分混用")
        elif pr in tj:
            kinds.add("通假")
        elif H.registered_variant(shape, o, include_tongjia=False):
            kinds.add("同义异体")
        elif pr in H.EASY_CONFUSED_PAIRS or pr in reg:
            kinds.add("形近异义")
        else:
            kinds.add("其他")
    return next(k for k in _RANK if k in kinds)


def scores_problem(ch: str, cand, scores) -> str | None:
    """cand_scores 要完整可用（GM4 复核 12-28）：是 dict；放行字自己在里面；候选里每个异字（单个真字）也都在里面；分数都是有限的数（NaN／inf／非数值不行）。
    只查 dict 会让 {}、缺放行字、缺候选异字都被当成「没有竞争字」放过。→ 原因或 None。"""
    import math
    if not isinstance(scores, dict) or not scores:
        return "要带 cand_scores（候选前 4 的分数 {字:分数}，放行字自己也要写）"
    def ok(v):
        try:
            return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
        except (TypeError, ValueError):
            return False
    if ch not in scores:
        return f"cand_scores 里没有放行字「{ch}」自己的分数"
    cand = cand if isinstance(cand, str) else "".join(cand or "")
    miss = [c for c in dict.fromkeys(cand) if _one(c) and c != ch and c not in scores]
    if miss:
        return f"cand 里的候选字「{'、'.join(miss)}」在 cand_scores 里没有分数"
    badv = [c for c, v in scores.items() if not ok(v)]
    if badv:
        return f"cand_scores 里「{'、'.join(map(str, badv))}」的分数不是有限的数"
    return None


def _pair_problem(p: dict, code: str, ch: str, ref, mach) -> str | None:
    claimed = p.get("pair_kind")
    if claimed not in PAIR_KINDS:
        return f"{code} 要带 pair_kind（{'、'.join(PAIR_KINDS)}），现在是 {claimed!r}"
    bad = scores_problem(ch, p.get("cand"), p.get("cand_scores"))
    if bad:
        return f"{code} {bad}，核不了字对竞争，不放"
    from .cand_gate import payload_book
    bk = payload_book(p)
    pool = relevant_cands(ch, p.get("cand"), p.get("cand_scores"), bk) + str(ref or "") + str(mach or "")
    try:
        real = pair_kind(ch, pool, bk)
    except Exception as e:       # 登记表读不到：不知道字对类型→从严
        return f"{code} 的字对类型核不了（登记表读不到：{type(e).__name__}），不放"
    if real != claimed:
        return f"{code} 的 pair_kind 自报「{claimed}」与登记表复算「{real}」不符"
    if real in ("同义异体", "通假", "其他", "混用", "部分混用"):
        return f"{code} 不能放「{real}」的字对（同义异体只按字形判、通假字留待审、其他类型要另有依据、混用字组按文意规则走；部分混用字组＝未末、全唐文日曰，刻形只有一点区分度，走字组模型＋文意通道）"
    return None
