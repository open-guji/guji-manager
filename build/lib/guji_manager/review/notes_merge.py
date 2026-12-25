# -*- coding: utf-8 -*-
"""把中心库 ai_notes（``feedback/notes/<册>.jsonl``）的 AI 分析摘要重挂到开着的待审条目上（不重跑、不换包）。

起因（GM4 12-03）：GM3 批 gm3-wenyi-20261203 的 83 条 notes 推库后，条目上一条也没挂上——AI 摘要只在 ``guji land``
换包对账时挂（``land_enrich.merge_cards``），而且只挂 cv 本轮 pending_cells 里的格；notes 后写、没再 land 的册，
以及人工／脚本加的条目（不在 cv 单上），都一直是旧一批的 ai 或没有。

    guji pending notes <册> -w <工作区> [--dry-run]

配对：先按（册，u），再按格号（``dian_trace.find_note``）。只动 open 条目。
写的键：``ai``／``dnote``／``dout``／``refs`` 照这格最新一行 notes 重算（新值没有的键删掉）；``ctx`` 只在条目原来没有 ctx
或原 ctx 就是点校倾向字（``src=punct_llm``）时跟着换，机器 ctx 不碰。幂等：算出来和现有一样的不追加。
"""
from __future__ import annotations

from .dian_trace import dian_for, norm_vol
from .pending_items import ItemStore
from .proof_fields import DIAN_SRC, pending_fields

OP = "ai_notes"
WHY = "重挂 ai_notes AI 分析摘要"
KEYS = ("ai", "dnote", "dout", "refs")


def note_fields(idx: dict, book: str, r: dict) -> dict | None:
    """这条目按 notes 应有的 AI 字段（含 ``ctx`` 候选）；找不到 notes 返回 None。"""
    doc = r.get("doc") or {}
    m = (doc.get("grp") or {}).get("m") if isinstance(doc.get("grp"), dict) else None
    d = dian_for(idx, cell=r.get("cell"), book=book, u=r.get("u"), extra_cands=m)
    if d is None:
        return None
    return pending_fields({"dian": d})


def merge_notes(store: ItemStore, idx: dict, book: str, *, by: str, why: str = WHY) -> dict:
    """返回计数 {open, 追加, 已有, 无 notes}。调用方负责 ``store.save()``。"""
    n = {"open": 0, "追加": 0, "已有": 0, "无 notes": 0}
    for r in store.by_state("open"):
        n["open"] += 1
        f = note_fields(idx, book, r)
        if f is None:
            n["无 notes"] += 1
            continue
        doc = r.get("doc") or {}
        upd = {k: f.get(k) for k in KEYS if doc.get(k) != f.get(k)}
        old_ctx = doc.get("ctx")
        if (not old_ctx or (isinstance(old_ctx, dict) and old_ctx.get("src") == DIAN_SRC)) and old_ctx != f.get("ctx"):
            upd["ctx"] = f.get("ctx")
        upd = {k: v for k, v in upd.items() if not (v is None and k not in doc)}
        if not upd:
            n["已有"] += 1
            continue
        store.set_fields(r["id"], upd, by=by, why=why, op=OP)
        n["追加"] += 1
    return n


__all__ = ["merge_notes", "note_fields", "norm_vol"]
