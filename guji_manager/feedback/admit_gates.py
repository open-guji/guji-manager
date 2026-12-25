# -*- coding: utf-8 -*-
"""字形库入库前两道闸（GM2 12-25，CV0 要求）：①首次入库的字（本库一例都没有）只能用户定；②跟随格不当新刻例。

自动入库（auto_admit）和按格补库（ops/admit_cells）共用。**每次运行都重新判**，不看已记的跳过账：放行（用户点头、字进了放行表）
之后下一轮就能入库；被闸挡下的事件只记跳过账、**不记已消费**。
- 首次字放行表：tools/dianjiao/ai_hold/首次字放行.tsv（列：ws、字、依据；#开头为注释），或命令行 `--allow-first-time 字表`。
- 跟随格名单读不到就报错（不静默放行）。
"""
from __future__ import annotations

import importlib
import os

FIRST_TIME = "首次入库字待用户定"
FOLLOW = "跟随格不入库"
#: 这两类原因不进「已跳过就不再判」的过滤：每轮都重判，条件变了（放行、名单撤出）当轮就能入库
RECHECK_REASONS = frozenset({FIRST_TIME, FOLLOW})
ALLOW_LIST_NAME = "首次字放行.tsv"


def _ws_id() -> str | None:
    from .._cv import workspace_id
    d = os.environ.get("GUJI_WORKSPACE")
    try:
        return workspace_id(d) if d else None
    except Exception:  # noqa: BLE001
        return None


def allowed_first_time(ws: str | None = None) -> set[str]:
    """放行表里这个工作区放行的字（表里 ws 写 * 的所有书都放行）。表读不到＝空集（更严，不放行）。"""
    _ah = importlib.import_module("guji_manager.ai_hold")      # 晚绑定：直接 import 会把本模块拉进 30 模块的环（test_import_cycles）
    try:
        text = _ah._ahd.read_text(_ah._F.with_name(ALLOW_LIST_NAME))
    except OSError:
        return set()
    out = set()
    for ln in text.splitlines():
        c = [x.strip() for x in ln.split("\t")]
        if ln.strip() and not ln.startswith("#") and len(c) >= 2 and c[1] and (c[0] in ("*", ws or "")):
            out.add(c[1])
    return out


def first_time_ids(pairs, db_path=None, allow=()) -> dict[str, str]:
    """{事件号: 字}：事件的字在本机字形库里一例都没有，且不在放行字集里。"""
    from .._cv import GlyphDB, fold_compat, glyph_db_path
    _unmojibake = importlib.import_module("guji_manager.feedback.consumers")._unmojibake
    allow = set(allow)
    db = GlyphDB(str(glyph_db_path(db_path)))
    out = {}
    try:
        for e, _d in pairs:
            ch = fold_compat(_unmojibake((e.payload or {}).get("shape") or (e.payload or {}).get("char")))
            if not ch or ch in allow:
                continue
            n = db.conn.execute("SELECT COUNT(*) FROM exemplars x JOIN glyphs g ON g.glyph_id = x.glyph_id WHERE g.char = ?", (ch,)).fetchone()[0]
            if not n:
                out[e.id] = ch
    finally:
        db.close()
    return out


def follow_ids(pairs, ws: str | None) -> set[str]:
    """名单里的跟随格事件。名单读不到（空）直接报错，不静默放行。"""
    fm = importlib.import_module("guji_manager.follow_mark")
    if not fm._list_text().strip():
        raise RuntimeError("跟随格名单读不到（tools/dianjiao/ai_hold/跟随格.tsv），不能判跟随格，停")
    out = set()
    for e, _d in pairs:
        a = getattr(e.target, "anchor", None)
        u = a.get("u") if isinstance(a, dict) else None
        if u is not None and fm.in_follow_list(ws, e.target.book, u):
            out.add(e.id)
    return out


def gate(pairs, db_path=None, ws: str | None = None, allow=()):
    """→ (放行的 pairs, {事件号: 原因})。原因是 FIRST_TIME／FOLLOW。"""
    ws = ws or _ws_id()
    why: dict[str, str] = {}
    for i in follow_ids(pairs, ws):
        why[i] = FOLLOW
    rest = [(e, d) for e, d in pairs if e.id not in why]
    allow = set(allow) | allowed_first_time(ws)
    for i, ch in first_time_ids(rest, db_path, allow).items():
        why[i] = f"{FIRST_TIME}（{ch}）"
    return [(e, d) for e, d in pairs if e.id not in why], why
