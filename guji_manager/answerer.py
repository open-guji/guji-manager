"""作答者分类（GM3＋GM4＋GM2 12-28）：一条裁定／票是谁答的，三类：
  own      用户本人——登记名单里的会员号／匿名号（owner_ids，不看票行级别：本人票有记在读者级的），用户本人的显示名与控制台（sheldon／user／local-dev@…）；
  internal 内部写入者——内部工具把用户的点选转写成事件（ZM 代写、按簇选页、user_batch、orphan-backfill、zizhai／kan-merge、CV／KX／QTW 的点选批……）；
           必须是人裁级才算；要能追到用户原票才算「本人」，所以关卡「两次认不出」只数 own，无字保护取 own＋internal；
  other    其他——别的会员／匿名号（哪怕记成人裁级）、AI（claude-*、model、ZM-AI…）、user-authorized／AGY（全唐文 647 行）、没见过的写法。
没见过的写法一律归 other（宁可不保护也不乱保），由 ``unseen`` 统计报出来。无提交人：人裁级旧事件算 own。
本模块是叶子（只在函数里读 owner_ids），无守卫／关卡／监控／导出护字／换包排除失效名单共用，别各写一份。"""
from __future__ import annotations

import re

OWN, INTERNAL, OTHER = "own", "internal", "other"

_OWN_EXACT = frozenset({"user", "sheldon"})
_OWN_PREFIX = ("sheldon", "local-dev@")                      # sheldon／Sheldon／sheldon-B／sheldon@review-page／sheldon-cluster-click…；本机控制台
# 显示名任何线都能自己填，光名字像不够：这些大写写法要来源是登记过的点选页才算（行里没带来源就按名字，带了来源不在名单里降为 other）
_NAME_NEEDS_SOURCE = {"sheldon-a": None, "sheldon-c": None, "sheldon": None}
REGISTERED_PAGES = frozenset({"v01_closeout_card", "v01_low3_card", "char_review", "web_vote", "review_page", "cluster_click", "console"})
_INTERNAL_RE = re.compile(
    r"^(zm$|zm[/_-](?!ai)|用户按簇选页|user_batch$|orphan-backfill$|web_vote_owner$|artifact$|zizhai/|cv\d/variant-clicks|kx/requery|qtw(-clickgap)?$)", re.I)
_HEX = re.compile(r"^[0-9a-f]{8,}$")


def _tokens(row: dict) -> list[str]:
    return [t.strip() for k in ("submitted_by", "by") for t in str(row.get(k) or "").split("、") if t.strip()]


def classify_token(t: str, level: str, source: str | None = None) -> str:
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
    if tl in _OWN_EXACT or any(tl.startswith(p) for p in _OWN_PREFIX):
        if t[:1].isupper() and source is not None and source not in REGISTERED_PAGES:
            return OTHER                                                      # 大写显示名但来源不是登记过的点选页：不认
        return OWN if level == "human" or tl in _OWN_EXACT or tl.startswith("sheldon") else OTHER
    if _INTERNAL_RE.match(t):
        return INTERNAL if level == "human" else OTHER
    return OTHER


def classify(row: dict) -> str:
    """整行的作答者类别：各提交人逐个分类，取最差的（有 other 就是 other，否则有 internal 就是 internal，全是 own 才是 own）。"""
    level = str(row.get("level") or "")
    toks = _tokens(row)
    if not toks:
        return OWN if level == "human" else OTHER
    src = row.get("source")
    cs = [classify_token(t, level, src if isinstance(src, str) else None) for t in toks]
    return OTHER if OTHER in cs else (INTERNAL if INTERNAL in cs else OWN)


def is_own(row: dict) -> bool:
    return classify(row) == OWN


def is_own_or_internal(row: dict) -> bool:
    return classify(row) in (OWN, INTERNAL)
