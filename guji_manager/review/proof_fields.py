"""审阅卡 → guji-proof 0.2 新增字段（GUJI-557）。

只**加**字段，不改 0.1 已有的 `id`／`a`／`method`／`review`／`channel`／`cand`；cv 引擎不动。
字段口径见 ai-team `team/CV/guji-proof-0.2-字段表-GUJI-557.md`。输入是 `review.cards.cards()` 出的卡
（建议传 `cls="*"`，卡上才有 `cls`／`cls_sub`），输出是纯 dict，由整理侧导出脚本并进册级
`NNN.pending.json` 的 `cells[]` 或章 `proof.json` 的 `cells[]`。

- `pending_fields(card)`：册级 pending 用的全部字段（`img`／`ex` 由雪碧图脚本另加，这里不出）。
  卡上带了 `alt`（`review.alt_cands` 出待审单时算好的相似字，`guji audit alt`）就原样带出：
  `[{c, s, p, src}]`，按字块图相似度排好，`p`＝从哪个近似字查来，`src`＝哪几家（v/rt/zi/near/piv）。
- `grp`：形近字组的组内全部字（cv #1921 起 Step7 `evidence.group.members`，如 己巳已、日曰目），
  `{id, m:[字…]}`，网页给组内每个字出选择按钮。旧产物没有 members 就不出这个键，网页照旧只用别的候选。
- 卡上带了 `cands`（`review/cands_field`，候选字线 `cands/1`）就原样带出。
- `ref_fill`：主参校本这一位缺字（〓／▣／私用码）时，第二份参校本（册配置 `references[].use: fill`）
  按上下文补来的字（cv #2233 align_ref `ref_fill`，GUJI-778），出 `{c, src:"ref_fill", label, match, ctx}`。
  **只作预填候选**：不算人裁、不进裁定库、不改放行与 `pending_reason`（仍 `ref_lacuna`），也**不并进 `cands/1`**
  （免得被现算名次、collect 当成机器候选）；网站按它预填、注明来源。
- `slim_fields(card)`：章 `proof.json` 瘦身形态，只带 `cls`／`why`／`conf`。
"""
from __future__ import annotations

from .cards import doubt_codes
from .group_members import group_of  # noqa: F401  出单脚本也从这里取

PROOF_FIELDS_SCHEMA = "guji-proof/0.2"
LIB_TOP_N = 5
CTX_WHY_MAX = 400   # 同 dian_trace.WHY_MAX（11-26 放宽）
DIAN_SRC = "punct_llm"
REF_FILL_SRC = "ref_fill"    # 补缺本预填字的来源（GUJI-778）：不是人裁，网站注明来源
REFS_MAX = 5
NO_DOUBT = ["none"]          # 无疑问码但仍待审时的占位


def why_codes(card: dict) -> list[str]:
    """待审原因机器码；`doubts` 里的中文说明不要，没有码写 `["none"]`。"""
    return doubt_codes(card.get("doubts")) or list(NO_DOUBT)


def _num(x, nd: int) -> float | None:
    return None if x is None else round(float(x), nd)


def _lib_top(db: dict) -> list[dict]:
    out = []
    for cand in (db.get("candidates") or [])[:LIB_TOP_N]:
        c, s = cand[0], cand[1]
        out.append({"c": c, "s": _num(s, 4)})
    return out


def _stale(sv: dict) -> dict | None:
    c = ((sv.get("verdict") or {}).get("shape")) or ""
    if not c:                      # 旧裁决是「非字／没有」时没有预勾字
        return None
    return {"c": c, "ts": sv.get("ts"), "state": "withdrawn" if sv.get("withdrawn") else (sv.get("status") or "stale")}


def _refs(raw) -> list[dict]:
    """来源链接 [{u, t}]：只收 http(s)，最多 REFS_MAX 条，标题截 60 字；坏项丢弃。"""
    out = []
    for r in raw or []:
        u = str((r or {}).get("u") or "").strip()
        if u.startswith(("http://", "https://")) and len(out) < REFS_MAX:
            out.append({"u": u, "t": str(r.get("t") or u)[:60]})
    return out


def pending_fields(card: dict) -> dict:
    """卡 → 0.2 新增字段（键序固定；值为空的键不出）。不含 `img`／`ex`。"""
    out: dict = {}
    # 待审原因（`review/reasons.stamp_cards`，`cards()` 出卡时已判好）：卡上有就带上，离线拿卡出单（SJ 跑批
    # mkpending）也有原因码，pending-stats 不再全记 unknown（SJ v0.1 预检 11-16）。republish 出单随后照旧重判覆盖。
    if card.get("pending_reason"):
        out["pending_reason"] = str(card["pending_reason"])
        if card.get("pending_reason_detail"):
            out["pending_reason_detail"] = str(card["pending_reason_detail"])
    out["why"] = why_codes(card)
    # 卡片类别 `cls`／`cls_sub` 不再写进待审单（用户 11-04 定，单上的原因只看 `pending_reason`）；
    # 控制台按类别审仍用卡上的 `cls`，那是控制台自己的筛选，不出单。
    db = card.get("db")
    if db:
        out["lib_top"] = _lib_top(db)
        out["lib"] = {"verdict": db.get("verdict"), "cov": _num(db.get("cov"), 4), "wmax": _num(db.get("wmax"), 1)}
        out["conf"] = _num(db.get("cov"), 4)
    ctx = card.get("ctx")
    if ctx and ctx.get("margin") is not None:
        # 字表 ctx.c 是字符串：上下文没给出字（先验、领先幅度不足）时写 ""，不写 null
        out["ctx"] = {"c": ctx.get("char") or "", "margin": _num(ctx["margin"], 4), "src": ctx.get("source") or ""}
        if ctx.get("why"):         # 点校倾向字的理由（src=punct_llm，≤200 字）；网页只提示不预选
            out["ctx"]["why"] = str(ctx["why"])[:CTX_WHY_MAX]
        out["margin"] = _num(ctx["margin"], 4)
    dian = card.get("dian")
    if dian:
        # 点校倾向字（点校阶段 AI 文意判读，未放行的格）：占用 ctx 位，src 固定 punct_llm；网页提示不预选
        why = str(dian["why"])[:CTX_WHY_MAX] if dian.get("why") else ""
        if dian.get("char"):
            out["ctx"] = {"c": dian["char"], "src": DIAN_SRC, **({"why": why} if why else {})}
        elif why:
            out["dnote"] = why         # 没有倾向字（弃权、字不在候选）时只带查证备注
        if dian.get("out"):
            # 点校判出的候选外字（高／中把握）：网页当可选按钮显示，不预选（GM3 11-26：候选外的字人审可直接选）
            out["dout"] = [c for c in dian["out"] if isinstance(c, str) and len(c) == 1]
        refs = _refs(dian.get("refs"))
        if refs:
            out["refs"] = refs
        if isinstance(dian.get("ai"), dict):
            out["ai"] = dian["ai"]         # AI 分析摘要（一句话常显、详情与检索记录折叠），网站优先用它
    ref = card.get("ref")
    if ref and ref.get("char"):
        out["ref"] = {"c": ref["char"], "op": ref.get("op")}
    rf = card.get("ref_fill")
    if rf and isinstance(rf.get("char"), str) and rf["char"]:
        out["ref_fill"] = {"c": rf["char"], "src": REF_FILL_SRC, "label": str(rf.get("src") or ""),
                           "match": int(rf.get("match") or 0), "ctx": int(rf.get("ctx") or 0)}
    ocr = [{"c": t[0], "src": "ocr"} for t in (card.get("ocr") or []) if t and t[0]]
    if ocr:
        out["ocr"] = ocr
    sv = card.get("stale_verdict")
    if sv:
        st = _stale(sv)
        if st:
            out["stale"] = st
    occ = card.get("occluded")
    if occ:
        out["occ"] = {"c": occ.get("char") or "", "ref_blank": bool(occ.get("ref_blank"))}
    grp = card.get("grp")
    if grp and grp.get("m"):
        out["grp"] = {"id": grp.get("id") or "", "m": list(grp["m"])}
    cands = card.get("cands")
    if isinstance(cands, dict) and cands.get("list"):
        out["cands"] = cands          # `review/cands_field.build_cands` 出的 cands/1，原样带出；网站先读它，没有才退回 ref／lib_top／alt
    alt = card.get("alt")
    if alt:
        out["alt"] = [{"c": a["c"], "s": _num(a.get("s"), 4), "p": a.get("p") or "", "src": a.get("src") or ""}
                      for a in alt]
    return out


def slim_fields(card: dict) -> dict:
    """章 `proof.json` 瘦身形态：只加 `why`／`conf`（`cls` 11-04 起不出）。"""
    full = pending_fields(card)
    return {k: full[k] for k in ("why", "conf") if k in full}
