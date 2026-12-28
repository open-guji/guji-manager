"""作答者分类（GM3＋GM4＋GM2 12-28）：一条裁定／票是谁答的，三类：
  own      用户本人——登记名单里的会员号／匿名号（owner_ids，不看票行级别：本人票有记在读者级的），用户本人的显示名与控制台（sheldon／user／local-dev@…）；
  internal 内部写入者——内部工具把用户的点选转写成事件（ZM 代写、按簇选页、user_batch、orphan-backfill、zizhai／kan-merge、CV／KX／QTW 的点选批……）；
           必须是人裁级才算；要能追到用户原票才算「本人」，所以关卡「两次认不出」只数 own，无字保护取 own＋internal；
  other    其他——别的会员／匿名号（哪怕记成人裁级）、AI（claude-*、model、ZM-AI…）、user-authorized／AGY（全唐文 647 行）、没见过的写法。
没见过的写法一律归 other（宁可不保护也不乱保），由 ``unseen`` 统计报出来。无提交人：人裁级旧事件算 own。
本模块是叶子（只在函数里读 owner_ids），无守卫／关卡／监控／导出护字／换包排除失效名单共用，别各写一份。"""
from __future__ import annotations

import re

OWN, INTERNAL, OTHER, PENDING = "own", "internal", "other", "pending"
# pending＝出处待查（殿本「只有备注」668 行：写入方说是用户点的，原件没查到，等用户答复）：不算本人（关卡、两次认不出、盖字都不认），但无字保护照旧保（is_protected），免得因此被换包改掉

_OWN_EXACT = frozenset({"user", "sheldon"})
_OWN_PREFIX = ("sheldon", "local-dev@")                      # sheldon／Sheldon／sheldon-B／sheldon@review-page／sheldon-cluster-click…；本机控制台
# 显示名任何线都能自己填，光名字像不够：这些大写写法要来源是登记过的点选页才算（行里没带来源就按名字，带了来源不在名单里降为 other）
_NAME_NEEDS_SOURCE = {"sheldon-a": None, "sheldon-c": None, "sheldon": None}
REGISTERED_PAGES = frozenset({"v01_closeout_card", "v01_low3_card", "char_review", "web_vote", "review_page", "cluster_click", "console"})
_INTERNAL_RE = re.compile(
    r"^(gm4/sj-vote-char|zm$|zm[/_-](?!ai)|用户按簇选页|user_batch$|orphan-backfill$|web_vote_owner$|artifact$|zizhai/|cv\d/variant-clicks|kx/requery|qtw(-clickgap)?$)", re.I)
_HEX = re.compile(r"^[0-9a-f]{8,}$")


def _tokens(row: dict) -> list[str]:
    return [t.strip() for k in ("submitted_by", "submittedBy", "by") for t in str(row.get(k) or "").split("、") if t.strip()]


_OPINION = re.compile(r"意见来源\s*([^\s;；，,）)]+)")


def _source_text(row: dict) -> str:
    """行里的来源文字：row.source，或 extra.source／extra._ev.p.source（真行里来源多半在 extra 里，row.source 是空的）。"""
    out = []
    for d in (row, row.get("extra") if isinstance(row.get("extra"), dict) else {}, ((row.get("extra") or {}).get("_ev") or {}).get("p") if isinstance(row.get("extra"), dict) else {}, row.get("payload") if isinstance(row.get("payload"), dict) else {}):
        v = d.get("source") if isinstance(d, dict) else None
        if isinstance(v, str) and v:
            out.append(v)
    return "；".join(out)


def _opinion_source_own(src: str) -> bool | None:
    """「网站精校意见；意见来源 <号>」：号要用完整号对本人名单，两位前缀不足以认人；没有这段返回 None。"""
    m = _OPINION.search(src or "")
    if not m:
        return None
    code = m.group(1).strip()
    from .owner_ids import member_codes, anon_ids
    cl = code.lower()
    if cl.startswith("member:"):
        return code.split(":", 1)[1] in member_codes()
    if cl.startswith("anon:"):
        cl = cl.split(":", 1)[1]
    if len(cl) < 8:                                  # 太短（如 01／KP／bc）认不了人
        return False
    return any(a.startswith(cl) or cl.startswith(a[:8]) for a in anon_ids()) or code in member_codes()


_TIERS: dict | None = None
_PENDING_IDS: set | None = None


def _tiers() -> dict:
    """殿本 anon:sheldon／web_vote_owner 502 条：按事件号认本人并分档（config/answerer_tiers.tsv）。1＝单独点过，2＝整页收下默认字／聊天整批同意。"""
    global _TIERS, _PENDING_IDS
    if _TIERS is None:
        from pathlib import Path
        _TIERS = {}
        _PENDING_IDS = set()
        f = Path(__file__).parent / "config" / "answerer_tiers.tsv"
        if f.exists():
            for ln in f.read_text(encoding="utf-8").splitlines():
                if ln and not ln.startswith("#"):
                    p = ln.split("\t")
                    if "{" in p[0]:
                        raise ValueError(f"answerer_tiers.tsv 里有认不出的占位符：{p[0]}")
                    if len(p) >= 2:
                        _TIERS[p[0]] = int(p[1])
                        if len(p) >= 3 and p[2] in ("只有备注", "待查"):
                            _PENDING_IDS.add(p[0])
    return _TIERS


def _event_id(row: dict) -> str:
    for k in ("id", "event_id", "evt"):
        v = row.get(k)
        if isinstance(v, str) and (v.startswith("evt_") or v in _tiers()):     # 老事件号不都是 evt_ 开头（如 w3_…）
            return v
    return ""


_CLUSTER_MARK = re.compile(r"cluster_judge|cluster_label|cluster-click|variant-click|cf-variant|human_cluster|按簇|整簇|簇C\d|整页确认|整页收下|整组按钮")


def is_cluster_pick(row: dict) -> bool:
    """整簇／整页／整组点选（按标记认，不按书、不按批名）：source／提交人里带 cluster_judge、sheldon_cluster_label、cluster-click、variant-click、cf-variant、按簇、整簇、簇C01…
    用户 12-23 对整簇点选的答复：算人裁，但不当评测金标，觉得有错可以重问（GM4 2161，总管 12-28 定：这类一律第二档）。"""
    ex = row.get("extra") if isinstance(row.get("extra"), dict) else {}
    if any(k in str(ex.get("selection") or "") for k in ("整簇", "整页", "整组")):   # 档位只看点选方式 selection（GM4 2168）；not_gold 只决定当不当金标，不降档
        return True
    if str(row.get("batch") or "").startswith(("R-kx-zeng", "R-hs-cluster")):   # 汉书 R-hs-cluster 186 条查不清逐格还是整簇：WYG 答复前先第二档（GM4 2175）；            # 康熙 R-kx-zeng 122 条用户口述更正：先留第二档，等 KX 说清口述是逐格说的还是一句话管一类（逐格才回第一档）
        return True
    txt = _source_text(row) + "；" + "、".join(_tokens(row))
    return bool(_CLUSTER_MARK.search(txt))


def own_tier(row: dict) -> int:
    """本人行的档：1＝单独点过（关卡、两次认不出、考题答案只认它），2＝整页／整簇确认、聊天整批同意（不当金标）；不是本人返回 0。"""
    cl = classify(row)
    if _event_id(row) in _tiers() and cl in (OWN, INTERNAL):          # 追溯名单（事件号→档）：内部代写追到用户原票的才升
        return _tiers()[_event_id(row)]
    if cl == OWN and is_cluster_pick(row):                           # 整簇／整页确认／整组按钮点选：第二档（算本人裁定、受无字保护、AI 不能盖，不当金标）
        return 2                                                      # 内部代写（ZM 代写、CV0 variant-clicks 等）不能靠「整簇」二字升档，保持 0，等追到原票
    return 1 if cl == OWN else 0


def _dwell_is_zero(extra) -> bool:
    """extra.dwell_ms（或 _ev.p.dwell_ms）明写 0＝没人停留过；没有这个字段不算 0。"""
    if not isinstance(extra, dict):
        return False
    v = extra.get("dwell_ms")
    if v is None and isinstance(extra.get("_ev"), dict):
        v = (extra["_ev"].get("p") or {}).get("dwell_ms")
    try:
        return v is not None and float(v) == 0
    except (TypeError, ValueError):
        return False


def classify_token(t: str, level: str, source: str | None = None, extra=None) -> str:
    from .owner_ids import member_codes, anon_ids, owner_bys
    tl = t.lower()
    if tl.startswith("member:"):
        code = t.split(":", 1)[1]
        return OWN if (code in member_codes() or t in owner_bys()) else OTHER
    if tl.startswith("anon:"):
        h = tl.split(":", 1)[1]
        return OWN if h and any(a.startswith(h) or h.startswith(a[:8]) for a in anon_ids()) else OTHER
    if _HEX.match(tl):                                                       # 不带前缀的匿名号十六进制
        return OWN if any(a.startswith(tl) or tl.startswith(a[:8]) for a in anon_ids()) else OTHER
    if tl.startswith("user-authorized"):                                     # 全唐文 647 行（AGY 代升人裁）：不是本人作答
        return OTHER
    if tl.startswith("local-dev@") and _dwell_is_zero(extra):                 # 10-06 的 AI 代填批（gapfill／recheck 等）停留时间全是 0：按 AI 代写处理（ZM 2114）
        return OTHER
    if tl.startswith("local-dev@"):                                          # 本机控制台（殿本约 5,200 行 vol…-all-decide，来源空）：是用户点的还是脚本写的未查清（GM4 2110），先待查
        return PENDING if level == "human" else OTHER
    if tl in _OWN_EXACT or any(tl.startswith(p) for p in _OWN_PREFIX):
        if t[:1].isupper() and source is not None and source not in REGISTERED_PAGES:
            return PENDING if level == "human" else OTHER                    # 大写显示名但来源不是登记过的点选页：出处待查（受无字保护，不算本人、不关卡、不当金标；12-28 总管令）
        return OWN if level == "human" or tl in _OWN_EXACT or tl.startswith("sheldon") else OTHER
    if tl.startswith("zm/user-chat"):                                         # 殿本聊天整批同意里题面没点到的 2 格（ZM 12-28 2082）：不算本人
        return OTHER
    if _INTERNAL_RE.match(t):
        return INTERNAL if level == "human" else OTHER
    return OTHER


def classify(row: dict) -> str:
    """整行的作答者类别：各提交人逐个分类，取最差的（有 other 就是 other，否则有 internal 就是 internal，全是 own 才是 own）。"""
    level = str(row.get("level") or "")
    toks = _tokens(row)
    if not toks:
        return OWN if level == "human" else OTHER
    src_text = _source_text(row)
    if _event_id(row) in _tiers():                                    # 殿本：按事件号认档（不按提交人名）：档0＝别人（误记成本人／只有备注），档1、2＝本人
        if _tiers()[_event_id(row)] > 0:
            return OWN
        return PENDING if _event_id(row) in (_PENDING_IDS or ()) else OTHER
    if "转 A31 落人裁" in src_text or "协调者 10-27 转" in src_text:    # 殿本 A32／A33 24 条：AI 会话改字经协调者落成人裁级，归别人
        return OTHER
    if "网站精校意见" in src_text and not _OPINION.search(src_text):   # 网站精校意见转写行没写来源：归别人
        return OTHER
    # 来源取行里能找到的全部来源文字（row.source 常是空串，真来源在 extra 里：12-28 史記 08:1807 等 5 格用户本人的 Sheldon 行 source 在 extra.source＝v01_closeout_card，
    # 旧写法只看 row.source＝''，被当成「来源不在登记页」降为 other）：有登记页就按登记页，有来源但都不是登记页才算不认，完全没来源按名字
    _parts = [x.strip() for x in re.split(r"[；;]", src_text) if x.strip()]
    src = next((x for x in _parts if x in REGISTERED_PAGES), None) or (src_text if _parts else None)
    cs = [classify_token(t, level, src, row.get("extra")) for t in toks]
    # 同一次网站提交带「本人登记会员号＋一个未登记匿名号」（脉经 52 条）：登录会员即投票人，整行归本人；匿名号单独出现仍归别人
    if len(toks) > 1 and any(t.lower().startswith("member:") and c == OWN for t, c in zip(toks, cs)) \
            and all(c == OWN or t.lower().startswith("anon:") or _HEX.match(t.lower()) for t, c in zip(toks, cs)):
        cs = [OWN] * len(cs)
    res = OTHER if OTHER in cs else (PENDING if PENDING in cs else (INTERNAL if INTERNAL in cs else OWN))
    if res in (OWN, INTERNAL) and "cold_start_char_card" in src_text:      # 冷启动种子不算人裁：不算本人、不关卡，但无字保护照护（不许被改成 □）
        res = PENDING if level == "human" else OTHER
    if res in (OWN, PENDING):
        op = _opinion_source_own(src_text)          # 提交人写成 sheldon，但意见来源是别的号（或前缀认不了人）：归 other
        if op is False:
            return OTHER
    return res


def is_own(row: dict) -> bool:
    return classify(row) == OWN


def is_own_or_internal(row: dict) -> bool:
    return classify(row) in (OWN, INTERNAL)


def is_protected(row: dict) -> bool:
    """换包无字保护认的作答者：本人＋内部写入者＋出处待查（pending）。"""
    return classify(row) in (OWN, INTERNAL, PENDING)
