"""刻形通道：回查首位刻例（cand_id）的来源事件，把来路归类，填 ``carved_form_problem`` 要的 ``cand_origin`` ／ ``cand_u``（GM3，12-24，CV0 775 第 4 条）。

闸（``release_write_guard.carved_form_problem``）只认 payload 里的字段；库里单看 ``level=human`` 分不出点错页默认写入、卡片抽样推到整批等几类，
所以由本模块回查来源事件再归类。**来路查不清一律不给 ``how``（闸就待审）**。库访问都由调用方注入（``admission_of``、``event_of``），
本模块不连库、不写库，纯函数，方便测试。

算「用户本人裁」的三类（``how``）：
- ``cluster_pick``：整簇点选且页上展示过（事件 ``extra.cluster``）；待重问的疑错格（``requery``：{(册, u)}）不算；
- ``card_self_judged``：卡片上亲自看判过——事件带逐格交互痕迹（``extra.dwell_ms`` > 0）；没有这个痕迹的（可能是点错页默认写入、抽样推到整批）不算；
- ``anchor_replay_same_char``：脚本重新落锚的事件（``extra.replay_of`` ＝原事件号）：原事件须能查到、自己属上面两类、且与重落锚后写的是同一个字；对不上或查不到不算。
钉版字形库里的首位刻例若已从现行库剔除（``in_current_lib`` 判 False），一律不给 cand_id／cand_origin，闸待审。
不算的（返回 ``how=None`` 和原因）：来源事件作废、级别不是 human、不是用户本人（``by``／``reviewer``／``actor`` 不在 ``USER_IDS``）、没有任何点选痕迹。
"""
from __future__ import annotations

from typing import Callable

#: 用户本人的票／账号（项目记忆「人裁认定」：会员票 member:KPMPK8HK、anon:010088dc 都是 sheldon 本人；整簇点选用户已定算人裁）。
USER_IDS = frozenset({"member:KPMPK8HK", "anon:010088dc", "sheldon", "user"})


def user_ids() -> frozenset:
    """用户本人的账号：``USER_IDS`` ＋环境变量 ``GUJI_OWNER_IDS``（逗号分隔；公开仓不写账号，库里 submitted_by 还有 Sheldon 等显示名，由环境补）。"""
    import os
    return USER_IDS | frozenset(x.strip() for x in os.environ.get("GUJI_OWNER_IDS", "").split(",") if x.strip())


def _extra(ev: dict) -> dict:
    p = ev.get("p") or ev.get("payload") or {}
    return {**(ev.get("extra") or {}), **(p.get("extra") or {})}


def _payload(ev: dict) -> dict:
    return ev.get("p") or ev.get("payload") or {}


def _who(ev: dict) -> set[str]:
    p = _payload(ev)
    return {str(x) for x in (ev.get("actor"), ev.get("reviewer"), ev.get("by"), ev.get("submitted_by"), p.get("by"), p.get("reviewer"), p.get("voter"), _extra(ev).get("voter")) if x}


#: 库里真实的整簇点选标记（CV0 12-24 试跑核过）：事件 source=cluster_judge，或 extra.selection=整簇点选，或批名前缀；extra.not_gold 也是整簇点选批带的。
CLUSTER_BATCH_PREFIXES = ("cluster2-1223-", "sanshi-bigpair-1223-")


def _base_how(ev: dict, key: tuple, requery) -> str | None:
    ex = _extra(ev)
    src = str(ev.get("source") or ex.get("source") or "")
    batch = str(ev.get("batch") or "")
    if ex.get("cluster") or src == "cluster_judge" or ex.get("selection") == "整簇点选" or ex.get("not_gold") or batch.startswith(CLUSTER_BATCH_PREFIXES):
        return None if key in (requery or ()) else "cluster_pick"
    if src == "web_vote":
        return "card_self_judged"                   # 网站单格投票（本人）
    # 字格网格卡 cold_start_char_card、逐格复核页 char-review*：是否单独点过查不到，按不算（CV0 试跑同口径）
    try:
        if float(ex.get("dwell_ms") or 0) > 0:
            return "card_self_judged"
    except (TypeError, ValueError):
        pass
    return None


def classify_event(ev: dict | None, *, key: tuple | None = None, requery=(), user_ids=None, event_of: Callable[[str], dict | None] | None = None,
                   written_char: str | None = None, inst_char: str | None = None, _depth: int = 0) -> tuple[str | None, str]:
    """→ (how | None, 原因)。``key``＝(册, u)，用来对 ``requery``；``written_char``＝本次要写的字（重落锚要同字）。"""
    if user_ids is None:
        user_ids = globals()["user_ids"]()
    if not ev:
        return None, "查不到来源事件"
    p = _payload(ev)
    if ev.get("voided") or ev.get("void") or p.get("voided"):
        return None, "来源事件已作废"
    if str(p.get("level") or ev.get("level") or "").lower() != "human":
        return None, f"来源事件级别不是 human（{p.get('level') or ev.get('level')}）"
    if not (_who(ev) & set(user_ids)):
        return None, "来源事件不是用户本人的票"
    if inst_char and (_payload(ev).get("shape") or ev.get("value") or "") not in ("", inst_char):
        return None, f"来源事件写的是「{_payload(ev).get('shape') or ev.get('value')}」，刻例标「{inst_char}」"
    ex = _extra(ev)
    if ex.get("replay_of"):
        if _depth >= 1 or event_of is None:
            return None, "重落锚事件，原事件查不了"
        orig = event_of(str(ex["replay_of"]))
        how, why = classify_event(orig, key=key, requery=requery, user_ids=user_ids, event_of=event_of, _depth=_depth + 1)
        if how not in ("cluster_pick", "card_self_judged"):
            return None, f"重落锚的原事件不算用户亲自判（{why}）"
        oc = (_payload(orig).get("shape") or _payload(orig).get("char") or "")
        nc = p.get("shape") or p.get("char") or ""
        if not oc or oc != nc or (written_char and nc != written_char):
            return None, "重落锚后的字与原裁定不是同一个字"
        return "anchor_replay_same_char", "脚本按原裁定同字重落锚"
    how = _base_how(ev, key or (), requery)
    if how:
        return how, "整簇点选" if how == "cluster_pick" else "卡片上亲自看判（有逐格交互痕迹）"
    return None, "没有整簇点选或逐格交互痕迹，可能是点错页默认写入或抽样推到整批，来路查不清"


def origin_for_candidate(cand_id: str | None, *, admission_of: Callable[[str], dict | None], event_of: Callable[[str], dict | None],
                         requery=(), user_ids=None, written_char: str | None = None,
                         in_current_lib: Callable[[str], bool] | None = None) -> dict:
    """首位刻例 ``cand_id`` → ``{"cand_origin": {...}, "cand_u": u|None}``（缺的键不给，闸就待审）。
    ``admission_of(id)`` → 字形库 admissions 一行 {provenance, evidence(dict|json), u?, book?}；``event_of(id)`` → 来源事件。"""
    out: dict = {}
    if not cand_id:
        return out
    adm = admission_of(cand_id)
    if not adm:
        return out
    ev_json = adm.get("evidence")
    if isinstance(ev_json, str):
        import json
        try:
            ev_json = json.loads(ev_json)
        except ValueError:
            ev_json = {}
    ev_json = ev_json or {}
    if in_current_lib is not None and not in_current_lib(cand_id):
        return out                                   # 钉版库里的刻例已从现行库剔除（例：史記 箧、装 12-17），不算独立证据（协调者 12-24）
    out["cand_id"] = cand_id
    u = adm.get("u", ev_json.get("u"))
    if u is not None:
        out["cand_u"] = u
    if adm.get("provenance") != "human" or str(ev_json.get("level") or "").lower() != "human" or not ev_json.get("event"):
        return out                                   # 库里就不是 human 来路／没记来源事件：不给 cand_origin
    book = adm.get("book") or ev_json.get("book")
    how, _why = classify_event(event_of(str(ev_json["event"])), key=(book, u), requery=requery, user_ids=user_ids, event_of=event_of, written_char=written_char, inst_char=adm.get('char'))
    if how:
        out["cand_origin"] = {"level": "human", "how": how, "event": str(ev_json["event"])}
    return out
