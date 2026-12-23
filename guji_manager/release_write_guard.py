"""放行写入一致闸（ILK-14，GM3 12-22）：AI 放行事件在**写入那一刻**的最后一道核，所有 AI 放行写入口都走这一个口。

事件级（每条 confirm、level=ai）：
  ① 候选内：行里带 machine／ref／cand 时，放行字（canon 之前的字）须在三者合集里（防写串：祇祗放揚、判末写榮）；
  ② u 与格号对得上：事件 u ＝ 册账里该格号的 u（册没账不核；有账不符＝串格）；
  ③ 码位已归一：写出去的字过 ``canon_release`` 后不变（读表失败由调用方的 ``load_norm_strict`` 抛错，不会走到这里当空表）；
  ④ 硬拦复核：刻形字对、异体形、须看图字对（``majority.hold_reason`` ＋ ``IMAGE_ONLY_PAIRS``），写批前 dry-run 没拦、写入时再核一遍。
批级：同一批里 同一 (册,u) 不同字、同一格号对应多个 u、同一格号重复 → 整批拒写（串了）。

不过的事件不写，原因返回给调用方记录；批级问题整批拒写。复用 majority 里已有的拦，不另写一套。"""
from __future__ import annotations

from collections import defaultdict
from typing import Callable, Iterable

from .codepoint_canon import canon_release


NO_RELEASE_REASONS = ("variant_tie", "iron_near_pair")
NO_CAND_OK_BASIS = frozenset({"ai_nochar", "nochar_ack"})


class BatchInconsistent(RuntimeError):
    """同批里字／格／u 串了：整批不写。"""


def _placeholder(ch: str) -> bool:
    """整理本占位：〓□▣、私用码（U+E000–F8FF、15／16 平面）不是真字。"""
    o = ord(ch)
    return ch in "〓□▣" or 0xE000 <= o <= 0xF8FF or o >= 0xF0000


def _payload(e) -> dict:
    return getattr(e, "payload", None) or {}


def _key(e) -> str:
    t = getattr(e, "target", None)
    return getattr(t, "key", "") or ""


def _book(e) -> str:
    t = getattr(e, "target", None)
    return str(getattr(t, "book", "") or "")


def _u(e):
    p = _payload(e)
    if p.get("u") is not None:
        return p.get("u")
    a = getattr(getattr(e, "target", None), "anchor", None) or {}
    return a.get("u") if isinstance(a, dict) else None


def check_event(e, *, norm, u_of: Callable[[str], object] | None = None, hold=None, exempt=None) -> str | None:
    """→ 不过的原因（中文），过了 None。``hold``＝(事件, 放行字, 其他候选, machine, ref) → 原因|None（用 ``majority.final_hold`` 包好）。"""
    p = _payload(e)
    if p.get("level") != "ai" or p.get("v") != "confirm":
        return None
    ch = p.get("shape")
    if not ch:
        return None
    if p.get("basis") == "carved_form":     # 刻形通道（用户 12-22 14:42 PST，经 SJ）：库首位＝刻形＝独立看图才过；不查候选／码位归一／硬拦（正是要写刻形本身）
        return carved_form_problem(p)
    fields = {x for x in (p.get("cand") or "") if x} | {x for x in (p.get("machine"), p.get("ref")) if x}
    wrote = ch
    # ⓪ 待审原因：variant_tie（异体两可）、iron_near_pair（cv 铁近对）不凭上下文放（near_form_guard 只收紧，不拦）
    if p.get("hold_flag"):        # 真实卡片的 variant_tie／iron_near_pair 是 evidence 标记，扫描时转成 hold_flag 带进来（pending_reason 里只有归类后的名字）
        return f"带 {p['hold_flag']} 标记：按口径不能凭上下文放行，留人审"
    pr = str(p.get("pending_reason") or "")
    if pr.startswith(NO_RELEASE_REASONS):
        return f"待审原因 {pr}：按口径不能凭上下文放行，留人审"
    # ⓪'' 文意放行（wenyi_*）必须带非空上下文：空上下文下三票只凭先验投票也会「一致」（QTW 12-22，086:21:9:4a 应为紀却放了已）
    if str(p.get("basis") or "").startswith("wenyi"):
        from .ctx_window import MIN_CTX
        cx = p.get("ctx") or {}
        n = sum(1 for ch in (str(cx.get("L") or "") + str(cx.get("R") or "")) if ch not in "□〓▣")
        if n < MIN_CTX:
            return f"文意放行没带足够上下文（左右合计 {n} 字 < {MIN_CTX}），不能放，退回待审"
    # ⓪' 三项候选全缺：候选核对、刻形、异体、须看图全空转 → 拒写（-nochar、ref_gap 等本来就可能没有候选的正常写入用 basis／no_cand_ok 豁免）
    if not fields and not (p.get("no_cand_ok") or str(p.get("basis") or "") in NO_CAND_OK_BASIS or "ref_gap" in str(p.get("basis") or "")):
        return "事件缺 machine／ref／cand，候选与硬拦核不了，拒写（确属无候选的写入请带 no_cand_ok）"
    # ① 候选内（写入的字可能已过 canon，候选与规范字两边都认）
    if fields:
        from .charnorm import fold_trad_simp
        ok = (wrote in fields or any(canon_release(f, norm, level="ai", exempt=lambda a, b: False) == wrote for f in fields)
              or fold_trad_simp(wrote) in {fold_trad_simp(f) for f in fields})      # 只这一项折叠繁简：机器首选简体、AI 录正字（单→單）不算候选外
        if not ok:
            return f"放行字「{wrote}」不在本格候选内（{''.join(sorted(fields))}），疑写串"
    # ①' 整理本字不在候选里、放行字又不等于整理本字：候选很可能取错了（脉经 5:55:9:7 放季、整理本悸；6:38:10:17 放年、整理本羊，
    #    12-22 备选列邻字读错位后三路盲读才发现）。1,714 行已写放行里只有整理本是〓占位的 7 行命中，占位／私用码不算整理本字 → 0 误拦。
    ref = p.get("ref") or ""
    cand = p.get("cand") or ""
    if ref and cand and len(ref) == 1 and wrote != ref and not _placeholder(ref):
        from .charnorm import fold_trad_simp
        if ref not in cand and fold_trad_simp(ref) not in {fold_trad_simp(c) for c in cand} and canon_release(ref, norm, level="ai", exempt=lambda a_, b_: False) not in cand:
            return f"整理本字「{ref}」不在候选「{cand[:10]}…」里，放行字「{wrote}」又不是整理本字：候选可能取错，须重判"
    # ② u 与格号
    if u_of is not None:
        k = _key(e)
        u = _u(e)
        if k and u is not None:
            try:
                real = u_of(k)
            except Exception as ex:  # noqa: BLE001
                return f"格号 {k} 查不到 u（{type(ex).__name__}）"
            if isinstance(real, int) and not isinstance(real, bool) and real != u:
                return f"事件 u={u} 与格号 {k} 在册账里的 u={real} 不符，疑串格"
    # ③ 码位归一
    again = canon_release(wrote, norm, level="ai", exempt=exempt)
    if again != wrote:
        return f"放行字「{wrote}」未按本书码位表归一（应为「{again}」）"
    # ④ 硬拦复核
    if hold is not None:
        others = fields - {wrote}
        why = hold(e, wrote, others, p.get("machine"), p.get("ref"))
        if why:
            return why
    return None


def carved_form_problem(p: dict) -> str | None:
    """刻形通道 payload 核（``basis="carved_form"``）：字形库首位（``lib1``）、一次独立看图读法（``vision``）、写入字（``shape``）三者同一字；
    文意不算证据，看不清（``vision`` 空／``unclear``）不放；半格另须取得到上下文（``ctx`` 非空）由调用方核。→ 不放的原因；过 → None。"""
    ch = p.get("shape")
    lib1, vis = p.get("lib1"), p.get("vision")
    if not ch or len(ch) != 1:
        return "刻形通道：写入字不是单字"
    if p.get("unclear") or not vis:
        return "刻形通道：独立看图没读清，不放，挂待审"
    if lib1 != ch or vis != ch:
        return f"刻形通道：库首位「{lib1}」／看图「{vis}」／写入字「{ch}」不一致，不放"
    # 库首位不能只靠整理本自动入库的刻例撑着（CV0 12-23：那样库首位与整理本是同一路，独立证据只剩看图；康熙 03 五个错标「為」）：
    # ``lib1_ref_only``（cv glyph_match 的 cand_ref_only 里含 lib1）为真 → 不放；没有这个键的旧产物，须带 ``lib1_nonref``（脚本查字形库得的
    # 「不靠整理本入库的刻例数」）≥1，否则不放、挂待审。
    gap = p.get("lib_gap")      # 库首位与次选（登记异体）的分差；<0.005（同 cv LIB_TIE_GAP／iron_near_pair_gap）库首位不单独作证，人裁刻例撑着也一样（CV0 12-23，专管史記擊／撃）
    if p.get("lib_tie") or (isinstance(gap, (int, float)) and not isinstance(gap, bool) and gap < 0.005):
        return "刻形通道：库首位与次选分差小于 0.005（lib_tie），库首位不单独作证，挂待审"
    if p.get("lib1_ref_only"):
        return "刻形通道：库首位只靠整理本入库的刻例，与整理本是同一路，不算独立证据，挂待审"
    if "lib1_ref_only" not in p:
        n = p.get("lib1_nonref")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            return "刻形通道：没有 lib1_ref_only，也没查到不靠整理本入库的刻例（lib1_nonref≥1），不放，挂待审"
    return None


def check_batch(evs: Iterable) -> None:
    """批级一致：同 (册,u) 不同字、同格号多 u、同格号重复，任一出现就抛 ``BatchInconsistent``。"""
    by_u: dict = defaultdict(set)
    by_key_u: dict = defaultdict(set)
    seen_key: dict = defaultdict(int)
    for e in evs:
        p = _payload(e)
        if p.get("level") != "ai" or p.get("v") != "confirm":
            continue
        b, k, u = _book(e), _key(e), _u(e)
        if u is not None:
            by_u[(b, u)].add(p.get("shape"))
            by_key_u[(b, k)].add(u)
        seen_key[(b, k)] += 1
    bad = [f"{b} u={u} 同批有多个字 {sorted(s)}" for (b, u), s in by_u.items() if len(s) > 1]
    bad += [f"{b} 格号 {k} 对应多个 u {sorted(s)}" for (b, k), s in by_key_u.items() if len(s) > 1]
    bad += [f"{b} 格号 {k} 同批写了 {n} 次" for (b, k), n in seen_key.items() if n > 1]
    if bad:
        raise BatchInconsistent("同批字／格／u 串了，整批不写：\n  " + "\n  ".join(bad[:30]))


def guard(evs: list, *, norm, u_of=None, hold=None, exempt=None) -> tuple[list, list[tuple[object, str]]]:
    """→ (可写事件, [(被拦事件, 原因)])；批级问题抛 ``BatchInconsistent``。"""
    evs = list(evs)
    check_batch(evs)
    ok, bad = [], []
    for e in evs:
        why = check_event(e, norm=norm, u_of=u_of, hold=hold, exempt=exempt)
        (bad.append((e, why)) if why else ok.append(e))
    return ok, bad
