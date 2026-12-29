"""放行写入一致闸（ILK-14，GM3 12-22）：AI 放行事件在**写入那一刻**的最后一道核，所有 AI 放行写入口都走这一个口。

事件级（每条 confirm、level=ai）：
  ① 候选内：行里带 machine／ref／cand 时，放行字（canon 之前的字）须在三者合集里（防写串：祇祗放揚、判末写榮）；
  ② u 与格号对得上：事件 u ＝ 册账里该格号的 u（册没账不核；有账不符＝串格）；
  ③ 码位已归一：写出去的字过 ``canon_release`` 后不变（读表失败由调用方的 ``load_norm_strict`` 抛错，不会走到这里当空表）；
  ④ 硬拦复核：刻形字对、异体形、须看图字对（``majority.hold_reason`` ＋ ``IMAGE_ONLY_PAIRS``），写批前 dry-run 没拦、写入时再核一遍。
批级：同一批里 同一 (册,u) 不同字、同一格号对应多个 u、同一格号重复 → 整批拒写（串了）。

不过的事件不写，原因返回给调用方记录；批级问题整批拒写。复用 majority 里已有的拦，不另写一套。"""
from __future__ import annotations

import re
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
    if p.get("basis") in ("carved_form", "blind2"):      # 只看图的通道：用户 12-24 13:44 PST「AI 只看图认字不算放行依据」，本通道过了自己的核还要有看图以外的依据
        why = vision_only_write_problem(p)
        if why:
            return why
    if p.get("basis") == "carved_form":     # 刻形通道（用户 12-22 14:42 PST，经 SJ）：库首位＝刻形＝独立看图才过；不查候选／码位归一／硬拦（正是要写刻形本身）
        return carved_form_problem(p)
    if p.get("basis") == "near_group_rule":   # 形近字组定稿口径（GM 12-29，三史重跑）：只此一路对 variant_tie 开例外，条件全在 near_group_rule.problem；登记表空着就一条不放
        from .near_group_rule import problem as near_group_problem
        return near_group_problem(p, actor=getattr(e, "actor", None), key=_key(e), norm=norm, u=_u(e), u_of=u_of, exempt=exempt)
    if p.get("basis") == "jiazhu_song":     # 夹注校勘小字「宋」单独放行（CV0 12-24 四条件；第四条 CV4 12-24 改判法）：条件不全、没开关都不放
        return jiazhu_song_problem(_key(e), p)
    if p.get("basis") == "blind2":          # 两路盲看通道（GM3 12-23 口径，乙类）：四样齐才过；上下文／待审标记／u／码位另核，候选与硬拦同刻形通道不查（正是要写刻形本身）
        return blind2_event_problem(e, p, norm=norm, u_of=u_of, exempt=exempt, hold=hold)
    glyph_wenyi = p.get("basis") == "glyph_wenyi"
    if glyph_wenyi:                         # 文意通道（旧名 glyph_wenyi；用户 12-24 起看图不算依据，GM3 12-27）：先核文意高把握，再照常过候选、u、码位、④硬拦（须看图字对不再豁免）
        why = glyph_wenyi_problem(p)
        if why:
            return why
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
        cx = p.get("ctx") if isinstance(p.get("ctx"), dict) else {}
        n = sum(1 for ch in (str(cx.get("L") or "") + str(cx.get("R") or "")) if ch not in "□〓▣")
        if n < MIN_CTX:
            return f"文意放行没带足够上下文（左右合计 {n} 字 < {MIN_CTX}），不能放，退回待审"
    # ⓪' 三项候选全缺：候选核对、刻形、异体、须看图全空转 → 拒写（-nochar、ref_gap 等本来就可能没有候选的正常写入用 basis／no_cand_ok 豁免）
    if not fields and not (p.get("no_cand_ok") or str(p.get("basis") or "") in NO_CAND_OK_BASIS or "ref_gap" in str(p.get("basis") or "")):
        return "事件缺 machine／ref／cand，候选与硬拦核不了，拒写（确属无候选的写入请带 no_cand_ok）"
    # ⓪'' 文意放行必带整理本字（ref）和机器首选（machine／lib1）键（值可空）：缺了异体写法拦核不了、事后也查不了（汉书 3,022 行文意放行只有 215 行带载荷，GM2 12-28）
    if str(p.get("basis") or "").startswith("wenyi") and not p.get("no_cand_ok") and not ("ref" in p and ("machine" in p or "lib1" in p)):
        return "文意放行事件没带整理本字／机器首选载荷（ref、machine／lib1 键），核不了异体写法，不放"
    # ⓪'''' AI 放行事件的 basis 必须是登记过的类别，载荷核值（GM3 12-28，GM4【1717】：basis 写中文自由文本就绕过 wenyi 载荷闸）。登记表 config/ai_basis.json；warn 档只记录、enforce 档拒写
    from . import ai_basis as _AB
    why = _AB.gate(p, where=_key(e))
    if why:
        return why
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
    # ①'' 邻格错位（CV4 12-24，只拦不放）：放行字等于前后 1–3 格的整理本字，不是本格的（载荷里带 nbr＝邻格整理本字时才核；文意各通道写入时带）
    if p.get("nbr") and ref and not _placeholder(ref):
        from .cand_gate import check_cell
        why = check_cell(value=wrote, ref=ref, lib1=p.get("lib1") or p.get("machine"), cand=None, nbr=p.get("nbr"))
        if why:
            return why
    # ①3 文意自动放行只留「放行字＝整理本字」（CV0 12-24 暂定，GUJI_REF_ONLY=0 关）：整理本空／读口错／coord 补来／≠放行字都不放
    if str(p.get("basis") or "").startswith("wenyi") and "ref" in p:
        from .cand_gate import ref_policy_hold
        why = ref_policy_hold(wrote, ref, p.get("ref_src"), p.get("book_id"), p.get("cand"), p.get("cur"))
        if why:
            return why
    # ①4 文意放行字与整理本字／现字／机器首选只差异体写法（FORM_FIRST_PAIRS 五对、登记表 class=same，如候𠋫）：不放（GM2 12-28；同一函数 near_pairs.form_variant_block，写入闸是所有写入路的公共口）
    if str(p.get("basis") or "").startswith("wenyi") or glyph_wenyi:
        from .near_pairs import form_variant_block, same_class_pairs
        why = form_variant_block(wrote, (p.get("ref"), p.get("cur"), p.get("lib1"), p.get("machine")), same_pairs=same_class_pairs(), norm=norm, ws=p.get("ws") or p.get("book_id"))      # 读不到登记表这里直接报错，不放
        if why:
            return why
        # ①5 未末、刺剌 不凭文意放（与多数票同一条规则）；未末 待审原因是 group_abstain（字组模型分不清）时照常走文意
        from .near_pairs import not_judged_reason
        why = not_judged_reason(ch, p.get("machine") or p.get("lib1"), p.get("ref"), p.get("cand") or "", p.get("pending_reason"))
        if why:
            return why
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
    if str(p.get("basis") or "").startswith("wenyi"):     # 文意类 basis 不能靠标签：载荷里要有可核的证据（GM3 12-27，GM4 复核；只管新写的，老事件不回查）
        why = wenyi_evidence_problem(p, ch)
        if why:
            return why
    return None


def jiazhu_song_problem(key: str, p: dict) -> str | None:
    """夹注校勘小字「宋」单独放行（CV0 12-24 定，CV4 复测改第四条）。**四条同时满足才放，缺一条进待审**：
    ① 在夹注内（格号末位带 a／b）；② 字库首位（``lib1``）也是「宋」；③ 两路盲读都读「宋」（``blind_a``、``blind_b``，出题时保留「是圈／不是字」的出口，
    载荷须带 ``circle_option_offered: True``）；④ 任一判圈函数都没判圈：``is_circle``（cv ``_is_circle``）为 False 且 ``symbol_class``（``classify_symbol``）不是 ``ring``。
    别的校勘用字不扩。开关 ``GUJI_JIAZHU_SONG=1`` 才开（缺省关：第四条换了判法，等 CV0 确认后改缺省开）。"""
    import os
    if os.environ.get("GUJI_JIAZHU_SONG") != "1":
        return "夹注「宋」单独放行：开关 GUJI_JIAZHU_SONG 没开（等 CV0 确认第四条新判法），不放"
    ch = p.get("shape")
    if ch != "宋":
        return "夹注「宋」单独放行：只限「宋」，别的校勘用字不扩"
    if not str(key).rsplit(":", 1)[-1][-1:] in ("a", "b"):
        return "夹注「宋」单独放行：不在夹注内（格号末位无 a／b），不放"
    if p.get("lib1") != "宋":
        return f"夹注「宋」单独放行：字库首位是「{p.get('lib1')}」，不是「宋」，不放"
    if p.get("blind_a") != "宋" or p.get("blind_b") != "宋":
        return f"夹注「宋」单独放行：两路盲读须都读「宋」（A「{p.get('blind_a')}」B「{p.get('blind_b')}」），不放"
    if p.get("circle_option_offered") is not True:
        return "夹注「宋」单独放行：盲读没保留「是圈／不是字」的出口（circle_option_offered），不放"
    if p.get("is_circle") is not False or "symbol_class" not in p:
        return "夹注「宋」单独放行：没带判圈结果（is_circle 须为 False、symbol_class 须有值），不放"
    if p.get("symbol_class") == "ring":
        return "夹注「宋」单独放行：classify_symbol 判为圈形，不放"
    return None


#: 刻例来路里算「用户本人裁」的几类（CV0 12-24 775）：整簇点选（页上展示过的格）、卡片亲自看判的、脚本重落锚按原裁定且同字。
#: 不算：点错页默认写入、卡片抽样推到整批的、重落锚对不上原裁定／查不到、待重问的疑错格。回查来源事件由写事件的脚本做，闸只认它填的 how。
CARVED_HUMAN_HOW = frozenset({"cluster_pick", "card_self_judged", "anchor_replay_same_char"})


def vision_only_write_problem(p: dict) -> str | None:
    """刻形／两路盲看通道写 AI 放行事件前的总闸（用户 12-24 13:44 PST「AI 只看图认字，算不算放行的依据：不算」，GUJI-878；GM2 12-25）：
    看图、刻形、两路盲看都算只看图；事件另须有结构化 ``basis_class`` 的看图以外依据（文意／全书固定写法／整理本同字／机器首选同字…，见 ``ai_hold.basis_class_backed``），
    没有就不放、挂网站待审（落书文那边 ``vision_only_unbacked`` 本来就拦，这里让写事件也不放）。用户逐批点过头的批（汉书书名 72 格等）已写、不在此列；
    要放行须命令行 ``--waive vision_only_write_ok=<理由> --ticket <号>``。"""
    from . import waive as _waive
    if _waive.on("vision_only_write_ok"):
        return None
    from . import basis_class as BC                 # 叶子模块；不导入 ai_hold（会成环）。整理本／机器首选同字这里按事件自带的值核，落书文时 ai_hold 再对着现行包核一遍
    bc, ch = p.get("basis_class"), p.get("shape")
    if BC.valid_class(bc):
        if bc == BC.REF_SAME:
            ok = bool(p.get("ref") and p.get("ref") == ch)
        elif bc == BC.MACHINE_SAME:
            ok = bool(p.get("machine") and p.get("machine") == ch)
        elif bc in BC.NEEDS_SOURCE:
            ok = bool(re.search(r"[/\\]|\.(?:tsv|png|jpe?g|md|json|pdf|txt)\b|cmsg_\w+|evt_\w+|GUJI-\d+", str(p.get("basis_note") or ""), re.I))
        else:
            ok = True
        if ok:
            return None
    return "只靠 AI 看图（刻形／两路盲看）不算放行依据（用户 12-24，GUJI-878）：没有 basis_class 的看图以外依据，不放，挂网站待审"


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
    # ── 刻形判法 v2（CV0 12-24 775，协调者定，非用户原话）：下面几条取不到也待审 ──
    if not (isinstance(gap, (int, float)) and not isinstance(gap, bool)):
        return "刻形通道：取不到库首位与次选的分差（lib_gap），硬条件核不了，挂待审"
    if p.get("shape_rerank"):
        return "刻形通道：首位是按形区分四对改排过的（首位分换成局部窗口分，与 cand_id 的刻例不对应），挂待审"
    if p.get("lib2_filler"):
        if not (isinstance(p.get("lib2_real_n"), int) and not isinstance(p.get("lib2_real_n"), bool) and p["lib2_real_n"] >= 1):
            return "刻形通道：次选是对家补位（分 0.0，分差虚大），对手侧没有真刻例（lib2_real_n≥1），分差不算数，挂待审"
    if not p.get("cand_id"):
        return "刻形通道：没有首位刻例号（cand_id，最终首位字由哪条刻例给出），挂待审"
    org = p.get("cand_origin")
    if not isinstance(org, dict) or org.get("level") != "human" or org.get("how") not in CARVED_HUMAN_HOW or not org.get("event"):
        return "刻形通道：首位刻例不是用户本人裁的（须 cand_origin＝{level:human, how∈整簇点选／亲自看判的卡／脚本按原裁定同字重落锚, event:来源事件}，且回查过来源事件），来路查不清，挂待审"
    if p.get("cand_u") is None or p.get("u") is None or str(p.get("cand_u")) == str(p.get("u")):
        return "刻形通道：首位刻例是本格自己（或没带 cand_u／u，核不了），自证不算独立证据，挂待审"
    if p.get("lib1_ref_only"):
        return "刻形通道：库首位只靠整理本入库的刻例，与整理本是同一路，不算独立证据，挂待审"
    if "lib1_ref_only" not in p:
        n = p.get("lib1_nonref")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            return "刻形通道：没有 lib1_ref_only，也没查到不靠整理本入库的刻例（lib1_nonref≥1），不放，挂待审"
    return None


_SHA256 = re.compile(r"[0-9a-f]{64}")
MIN_CONTROL_PER_SIDE = 3        # 对照格每侧至少 3 个真刻例（GM3 12-23）


def blind2_problem(p: dict, *, batch=None, batch_open=None) -> str | None:
    """两路盲看通道 payload 核（``basis="blind2"``，规则页 ``通用/夹注点名批次放开口径-1223.md`` 乙类）：事件须同时带四样，缺一样、任一样不对都不放：
    ① 两路各自读出的字 ``blind_a``、``blind_b``，都必须等于写入字 ``shape``（两路不同＝不放；不看库首位，库首位不作证据）；
    ② 答案文件路径 ``answer_file`` 与封存的 sha256 ``answer_sha256``（64 位小写十六进制），表示答案是先封存后对照的；
    ③ 对照：``control_ok`` 必须是 ``True``（对照格全对，有一格错就不是）；另带 ``control_n``（``{字: 该侧真刻例对照格数}``，
       写入字与对字两侧都要，每侧 ≥ ``MIN_CONTROL_PER_SIDE``＝3）和 ``control_src``（对照格来源：书／格号，非空）——``control_ok`` 只是自称，数与来源可查；
    ④ 批名 ``batch`` 在点名名单（``夹注格AI放行批.txt``）里；调用方知道批名时（``batch=``）须与载荷里的一致；
    ⑤ 两路独立（GM3 12-23）：``blind_a_model``≠``blind_b_model``（都非空；模型相同时须另带不同的 ``blind_a_prompt``≠``blind_b_prompt``），
       且 ``saw_text is False``（两路都没看过书文／写入字／候选）。
    看不清（``unclear``）也不放。→ 不放的原因；过 → None。上下文长度、待审标记等其余闸不在这里，由 ``blind2_event_problem`` ／
    ``ai_hold.jiazhu_batch_cell_ok`` 照旧核。"""
    ch = p.get("shape")
    if not ch or len(ch) != 1:
        return "两路盲看：写入字不是单字"
    if p.get("unclear"):
        return "两路盲看：有一路没读清，不放，挂待审"
    a, b = p.get("blind_a"), p.get("blind_b")
    if not a or not b:
        return "两路盲看：缺一路读字（blind_a／blind_b），不放"
    if a != ch or b != ch:
        return f"两路盲看：A 路「{a}」／B 路「{b}」与写入字「{ch}」不一致，不放"
    af, sha = p.get("answer_file"), p.get("answer_sha256")
    if not isinstance(af, str) or not af.strip():
        return "两路盲看：没有答案文件路径（answer_file），不放"
    if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
        return "两路盲看：没有答案封存 sha256（answer_sha256 须 64 位小写十六进制），不放"
    if p.get("control_ok") is not True:
        return "两路盲看：对照没有全对（control_ok 不是 True），不放"
    cn = p.get("control_n")
    if not isinstance(cn, dict) or ch not in cn or len([k for k in cn if k]) < 2:
        return "两路盲看：没有两侧的对照格数（control_n 须为 {字: 格数}，写入字与对字两侧都要），不放"
    for side, n in cn.items():
        if not isinstance(n, int) or isinstance(n, bool) or n < MIN_CONTROL_PER_SIDE:
            return f"两路盲看：「{side}」侧对照只有 {n!r} 个，每侧至少 {MIN_CONTROL_PER_SIDE} 个真刻例，不放"
    csrc = p.get("control_src")
    if not (isinstance(csrc, str) and csrc.strip()) and not (isinstance(csrc, (list, tuple)) and any(str(x).strip() for x in csrc)):
        return "两路盲看：没有对照来源（control_src：书／格号），不放"
    ma, mb = p.get("blind_a_model"), p.get("blind_b_model")
    if not (isinstance(ma, str) and ma.strip() and isinstance(mb, str) and mb.strip()):
        return "两路盲看：缺两路各自的模型（blind_a_model／blind_b_model），独立性查不了，不放"
    if ma.strip() == mb.strip():
        pa, pb = p.get("blind_a_prompt"), p.get("blind_b_prompt")
        if not (isinstance(pa, str) and pa.strip() and isinstance(pb, str) and pb.strip() and pa.strip() != pb.strip()):
            return f"两路盲看：两路模型相同（{ma}），又没有不同的 prompt 标识（blind_a_prompt／blind_b_prompt），不算独立，不放"
    if p.get("saw_text") is not False:
        return "两路盲看：saw_text 不是 False（须声明两路都没看过书文／写入字／候选），不放"
    pb = p.get("batch")
    if not isinstance(pb, str) or not pb.strip():
        return "两路盲看：事件没带批名（batch），不放"
    if batch is not None and str(batch).split("~", 1)[0] != pb.split("~", 1)[0]:
        return f"两路盲看：事件里的批名「{pb}」与调用方的批名「{batch}」不一致，不放"
    if batch_open is None:      # 读名单在叶子模块，不从 ai_hold 导入（ai_hold 已导入本模块，会成环）；ai_hold 调用时传自己的 jiazhu_batch_open
        from .jiazhu_batch_list import batch_listed as batch_open
    if not batch_open(pb):
        return f"两路盲看：批「{pb}」不在点名名单里，不放"
    return None


def blind2_event_problem(e, p: dict, *, norm, u_of=None, exempt=None, hold=None) -> str | None:
    """``check_event`` 的两路盲看分支：``blind2_problem`` ＋ 现有的上下文长度（≥MIN_CTX）、待审标记（hold_flag／variant_tie／iron_near_pair／diff_hold）、
    u 与格号、码位归一，＋ 硬拦复核（GM3 12-23）：前后字搭配（collocation_guard）、刻形字对、已有看图读法相反——撞了转待审。
    不查「候选合集」（写入字本就可以在候选外，如要写的刻形字）。硬拦复核要 ``hold`` 回调（``majority.final_hold``）和载荷 ``cand``（这格的候选／对字，至少含一个不同于写入字的字）；
    没有 ``hold`` 或没有 ``cand`` 就核不了，不放。"""
    why = blind2_problem(p)
    if why:
        return why
    from .ctx_window import MIN_CTX
    cx = p.get("ctx") if isinstance(p.get("ctx"), dict) else {}
    n = sum(1 for c in (str(cx.get("L") or "") + str(cx.get("R") or "")) if c not in "□〓▣○" and not c.isspace())
    if n < MIN_CTX:
        return f"两路盲看：没带足够上下文（左右合计 {n} 字 < {MIN_CTX}），不放"
    if p.get("hold_flag"):
        return f"带 {p['hold_flag']} 标记：按口径不能放行，留人审"
    pr = str(p.get("pending_reason") or "")
    if pr.startswith(NO_RELEASE_REASONS + ("diff_hold",)):
        return f"待审原因 {pr}：按口径不能放行，留人审"
    wrote = p["shape"]
    if u_of is not None:
        k, u = _key(e), _u(e)
        if k and u is not None:
            try:
                real = u_of(k)
            except Exception as ex:  # noqa: BLE001
                return f"格号 {k} 查不到 u（{type(ex).__name__}）"
            if isinstance(real, int) and not isinstance(real, bool) and real != u:
                return f"事件 u={u} 与格号 {k} 在册账里的 u={real} 不符，疑串格"
    again = canon_release(wrote, norm, level="ai", exempt=exempt)
    if again != wrote:
        return f"放行字「{wrote}」未按本书码位表归一（应为「{again}」）"
    why = collocation_conflict(wrote, str(cx.get("L") or ""), str(cx.get("R") or ""))
    if why:
        return f"前后字搭配矛盾：{why}"
    others = {x for x in (p.get("cand") or "") if x and x != wrote}
    if not others:
        return "两路盲看：事件没带候选／对字（cand），硬拦复核（刻形字对）核不了，不放"
    if hold is None:
        return "两路盲看：调用方没给硬拦复核（hold），不放"
    why = hold(e, wrote, others, p.get("machine"), p.get("ref"))
    if why:
        return why
    return None


_COLLOC = None


def collocation_conflict(ch: str, left: str, right: str) -> str | None:
    """前后字搭配硬检查（``tools/dianjiao/collocation_guard.conflict``）；装包后没有 tools/ 或读失败＝不检查（只拦不放）。
    和 ``collect.collocation_conflict`` 同一张表；这里单独加载是因为 collect 已（懒）导入本模块，反过来导入会成环。"""
    global _COLLOC
    if _COLLOC is None:
        from pathlib import Path
        f = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "collocation_guard.py"
        from . import ai_hold_dir as _ahd
        f = _ahd.resolve(f)           # 读不到＝抛 TablesUnavailable（不检查＝偏松，所以拒）
        _COLLOC = False       # 解析过了才记「没加载」，抛错时下次还会重试
        if f.exists():
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("_guji_collocation_guard_rwg", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)            # type: ignore[union-attr]
                _COLLOC = mod.conflict
            except Exception:  # noqa: BLE001
                pass
    return _COLLOC(ch, left, right) if _COLLOC else None


_PLACEHOLDER_MODELS = frozenset({"", "model", "unknown", "none", "null", "test", "default", "claude", "ai"})


_MODEL_ALIASES = frozenset({"sonnet", "opus", "haiku", "fable"})
_FULL_MODEL_RE = re.compile(r"^claude-(sonnet|opus|haiku|fable)-\d[\w.\-]*$", re.I)


def real_model_problem(model, alias_ok=False) -> str | None:
    """模型名要么是完整型号（claude-sonnet-5-5 之类），要么是别名 sonnet／opus／haiku 且 ``alias_ok``（调用方带了
    ``model_alias: true``＝「别名，型号未核实」）；空、占位（claude-session*、unknown 等）一律不认。→ 不认的原因；过 → None。"""
    m = str(model or "").strip()
    low = m.lower()
    if low in _PLACEHOLDER_MODELS or low.startswith("claude-session"):
        return f"模型名「{m}」不是真实模型名（空或占位如 claude-session），不认；请写完整型号如 claude-sonnet-5-5，或别名 sonnet／opus／haiku 并标 model_alias"
    if _FULL_MODEL_RE.match(m):
        return None
    if low in _MODEL_ALIASES:
        return None if alias_ok else f"模型名「{m}」是别名，必须同时标 model_alias=true（别名，型号未核实），不能当完整型号"
    return f"模型名「{m}」认不出：要么完整型号（claude-sonnet-5-5），要么别名 sonnet／opus／haiku 加 model_alias=true"


def _model_family(m: str) -> str:
    mm = re.match(r"^claude-(sonnet|opus|haiku|fable)", m)
    return mm.group(1) if mm else m


def _same_model_all(ms: list[str]) -> bool:
    """所有路是不是同一个模型：完整型号逐字相同，或别名（sonnet）与同系完整型号（claude-sonnet-5-5）互认为同一个；不同系、不同版本算不同。"""
    if not ms:
        return False
    for x in ms:
        for y in ms:
            if x == y:
                continue
            xa, ya = x in _MODEL_ALIASES, y in _MODEL_ALIASES
            if (xa or ya) and _model_family(x) == _model_family(y):
                continue
            return False
    return True


def wenyi_evidence_problem(p: dict, ch: str) -> str | None:
    """basis 以 ``wenyi`` 开头的新事件，载荷里要有真实证据，缺一样不放（GM3 12-27；老事件不走这里）：
      * 模型 ``model``（非空）；
      * 各路 ``routes``＝[{char, conf, ...}]：``wenyi_majority`` 至少 3 路、其余至少 2 路，每路字＝放行字、conf=high、不是两读皆通／专名；
      * 各路至少两个不同模型（同一模型判几遍只算一路；三条写入口同一条规则，12-29）；
      * ``wenyi_majority`` 另要 ``votes`` 全部同字（得票＝总票数≥3）。
    手改 basis 标签、没带证据的一律不认。→ 不放的原因；过 → None。"""
    b = str(p.get("basis") or "")
    need = 3 if b == "wenyi_majority" else 2
    rts = p.get("routes")
    if not str(p.get("model") or "").strip() and not (isinstance(rts, list) and rts and all(isinstance(r, dict) and str(r.get("model") or "").strip() for r in rts)):
        return f"文意依据缺字段：没有 model（模型），{b} 不认标签"
    if not isinstance(rts, list) or len(rts) < need:
        return f"文意依据缺字段：routes（各路判字）不足 {need} 路，{b} 不认标签"
    # 模型：每路可各写 model／model_alias；路上没写的用顶层 model／model_alias。两路是否不同模型看各路 model 字段。
    for i, r in enumerate(rts):
        if not isinstance(r, dict):
            return "文意依据：routes 里有不是对象的项"
        m = r.get("model") or p.get("model")
        if not str(m or "").strip():
            return f"文意依据缺字段：第 {i + 1} 路没有 model（模型），{b} 不认标签"
        al = r["model_alias"] if "model_alias" in r else p.get("model_alias")
        bad = real_model_problem(m, alias_ok=al is True)
        if bad:
            return f"文意依据：第 {i + 1} 路 " + bad
    for r in rts:
        if not isinstance(r, dict) or r.get("char") != ch or r.get("conf") != "high" or r.get("both") or r.get("isname") or r.get("name"):
            return "文意依据：各路判字／把握不一致（或有路是两读皆通、专名），不放"
    ms = [str(r.get("model") or p.get("model") or "").strip().lower() for r in rts]
    if _same_model_all(ms):                          # 同一模型多次采样只算一份文意证据（用户 12-22 口径；GM4 12-27 余项：写同一个模型的两路也能过）
        return "文意依据：各路是同一个模型，只算一路文意证据，不放（要两个不同模型各判一路）"
    if b == "wenyi_majority":
        v = p.get("votes")
        if not isinstance(v, dict) or v.get(ch, 0) < 3 or sum(v.values()) != v.get(ch, 0):
            return "文意依据：多数票不是全部同字（或不足 3 票），不放"
    return None


def glyph_wenyi_problem(p: dict) -> str | None:
    """文意＋字形通道 payload 核（``basis="glyph_wenyi"``，用户 12-23：混用字组以外的形近字「按文意和字形做判断，高置信度直接落定，
    只有特别不确定的再让我看」）。写入字要同时等于：
      * ``wenyi``＝{char, conf}：按上下文读出的字，把握须 high；
      * ``vision_reads``（可选）：看图读法只能拦不能放——12-24 起 AI 看图不算放行依据（GM3 12-27 收紧；原要求「两次看图同字」已去掉），有一次读成别字就不放；
      * 上下文真字 ≥ ``MIN_CTX``。
    混用字组本来只按文意，不要求走这里（刻形与文意相同、要给夹注半格补第二证据时也可以走）；异体对不走这里（只按刻形）。→ 不放的原因；过 → None。"""
    from .ctx_window import MIN_CTX
    ch = p.get("shape")
    if not ch or len(ch) != 1:
        return "文意通道：写入字不是单字"
    w = p.get("wenyi") or {}
    if w.get("char") != ch or w.get("conf") != "high":
        return f"文意通道：文意读作「{w.get('char')}」（{w.get('conf')}），不是高把握的「{ch}」，挂待审"
    # 用户 12-24：AI 看图不算放行依据（GM3 12-27 收紧）：不再要求「两次看图同字」，也不靠看图豁免④硬拦；带了看图读法的，有一次读成别字就挂待审（看图只能拦）
    reads = [(r.get("by"), r.get("char")) for r in (p.get("vision_reads") or [])]
    if any(c != ch for _, c in reads):
        return f"文意通道：看图读法「{'、'.join(str(c) for _, c in reads)}」与写入字「{ch}」不一致，挂待审"
    c = p.get("ctx") if isinstance(p.get("ctx"), dict) else {}
    if sum(1 for x in str(c.get("L") or "") + str(c.get("R") or "") if not _placeholder(x)) < MIN_CTX:
        return f"文意通道：上下文不足 {MIN_CTX} 字，挂待审"
    from .cand_gate import ref_missing_hold          # Model 12-24 建议：文意＋字形通道也核候选里有没有参校字（缺了且放行字≠参校 → 挂待审）
    why = ref_missing_hold(ch, p.get("ref"), p.get("cand"))
    if why:
        return "文意通道：" + why
    from .near_pairs import registry_variant_pairs
    variants = registry_variant_pairs()
    # 同义异体：AI 字与所有候选（含 cand 里每一个、机器首选、整理本）逐一核，任一是登记异体对就不放（GM4 12-27 复核：原来只核 machine／ref）
    allc = {x for x in (*(p.get("cand") or ""), p.get("machine"), p.get("ref")) if x and x != ch}
    vh = sorted(x for x in allc if frozenset((ch, x)) in variants)
    if vh:
        return f"文意通道：「{ch}」与「{'、'.join(vh)}」是异体，按刻形走刻形通道"
    # 登记混用字组（己已巳、日曰…）有自己的文意通道（只按文意、中置信不放、专名里留人审），不从本通道放
    from .cand_gate import mixed_groups_for         # 取书统一用 payload_book（ws／book_id 优先，册号不算书；取不到从严），GM4 12-28
    fc = {ch, *allc}
    for g in mixed_groups_for(p):
        if ch in g and any(x in g for x in fc if x != ch):
            return f"文意通道：「{ch}」与候选同在登记混用字组，走混用字组自己的文意口径，不走本通道"
    # 专名、两读皆通、各路不一致：一律不放
    if p.get("isname") or p.get("name") or w.get("name") or w.get("isname"):
        return "文意通道：专名（人名地名官名里的字），留人审"
    if p.get("both_ok") or w.get("both_ok") or p.get("both"):
        return "文意通道：两读皆通，留待审"
    rts = p.get("routes") or w.get("routes") or []
    if any((not isinstance(r, dict)) or r.get("char") != ch or r.get("conf") != "high" or r.get("both") or r.get("both_ok") or r.get("isname") or r.get("name") for r in rts):
        return "文意通道：各路判字／把握不一致（或有路读成两读皆通、专名），留待审"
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
