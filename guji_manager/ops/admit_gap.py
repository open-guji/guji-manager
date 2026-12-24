# -*- coding: utf-8 -*-
"""人裁「在决定表里、样本没进字形库」缺口日报（GM2 12-23）。

两类：①待入库：event 级别 human 的 confirm，glyphdb_admit 没消费、跳过账里也没有，超过 N 小时（写完没人 route，
如整簇判页批）；②被跳过：跳过账里记着（没绑上），按原因和批名汇总。只读，不写库。

用法：GUJI_WORKSPACE=<工作区> python3 -m guji_manager.ops.admit_gap [--hours 6]
"""
from __future__ import annotations

import argparse
import collections
from datetime import datetime, timedelta, timezone


_PICTURE_CHARS = {"", "〓", "□", "○", "◇", "▢", "■", "●"}


def no_lib(e) -> bool:
    """用户/来源标了不建库：payload.no_glyph_lib（含 extra 透传）或备注写「不建库」。查缺口要先剔掉（12-24 史記「解」两格教训）。"""
    p = e.payload or {}
    if p.get("no_glyph_lib") or (p.get("extra") or {}).get("no_glyph_lib"):
        return True
    return "不建库" in str(p.get("note") or "")


def triage(e, have: dict, ledger_cell_of_u) -> str:
    """一条待入库的 human confirm 事件按该不该补归类（日报用，GM2/ZM 12-23 殿本 200 条核对口径）：
    图片字／已在库／无 u（旧格号）／键过期／（用户本人的键过期单列）／真缺口。
    ``have``：{实例号: 字}（本机 glyph.db 入库行；没有 db 就给 {}）；``ledger_cell_of_u(book, page, u)``：账里 u 现指的格键。"""
    p = e.payload or {}
    shape = str(p.get("shape") or p.get("v_char") or "")
    if no_lib(e):
        return "标了不建库"
    if shape in _PICTURE_CHARS:
        return "图片字"
    key = e.target.key or ""
    parts = key.split(":")
    if parts and parts[0] == "v2":
        parts = parts[1:]
    a = e.target.anchor if isinstance(e.target.anchor, dict) else {}
    u = a.get("u") or p.get("u")
    if have.get("v2:" + ":".join(parts)) == shape:
        return "已在库"
    if not u:
        return "无u(旧格号)"
    book = e.target.book or (parts[0] if parts else "")
    page = parts[1] if len(parts) > 1 else ""
    try:
        cell = ledger_cell_of_u(book, int(page), u)
    except (TypeError, ValueError):
        cell = None
    if cell and cell != ":".join(parts):
        if have.get("v2:" + cell) == shape:
            return "已在库"
        who = (getattr(e, "actor", None) or "")
        return "键过期·用户本人" if who not in ("model", "") and (p.get("level") or "human") == "human" and who == "user" else "键过期"
    return "真缺口"


def gap(log, table, hours: float = 6.0, now: datetime | None = None, db_path=None) -> dict:
    """待入库缺口：human confirm 事件超过 N 小时没消费、跳过账也没有；扣掉图片字、已在库、旧格号无 u、键过期，
    只剩真缺口和「用户本人键过期」（单列、不扣）。读不到本机 glyph.db 时不做「已在库」这一扣。"""
    import sqlite3
    from ..feedback.auto_admit import _ledger_sig, pending_pairs, read_skips  # noqa: F401
    from ..feedback.consumers import _ledger_cell_of_u
    now = now or datetime.now(timezone.utc)
    cut = (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    pend = pending_pairs(log, table).get("glyphdb_admit", [])
    have: dict = {}
    try:
        from .._cv import glyph_db_path
        con = sqlite3.connect(f"file:{glyph_db_path(db_path)}?mode=ro", uri=True)
        have = {i: c for i, c in con.execute("SELECT instance_id, char FROM admissions")}
    except Exception:                                       # noqa: BLE001
        have = {}
    memo: dict = {}
    cat = collections.Counter()
    real = collections.Counter()
    user_stale = []
    seen = set()
    for e, _d in pend:
        if e.id in seen or getattr(e, "kind", "") != "confirm":
            continue
        seen.add(e.id)
        if str((e.payload or {}).get("level") or "human") != "human" or str(e.ts or "")[:19] > cut:
            continue
        c = triage(e, have, lambda bk, pg, u: _ledger_cell_of_u(bk, pg, u, memo))
        cat[c] += 1
        if c == "真缺口":
            real[e.batch or "?"] += 1
        elif c == "键过期·用户本人":
            user_stale.append(f"{e.target.key}（{e.batch}）")
    skipped = collections.Counter(f"{r.get('reason','?')}" for r in read_skips(log).values())
    return {"待入库_按类": dict(cat), "真缺口_按批": dict(real), "真缺口_合计": sum(real.values()),
            "用户本人键过期（不扣，单列）": user_stale[:50], "跳过_按原因": dict(skipped)}


def consumed_not_in_lib(log, db_path=None) -> dict:
    """已记「已消费」（glyphdb_admit），但库里没有这一格入库的 human confirm 事件（上限估计：含按设计不入库的——
    表格格 col≥100000、叠格 .n、no_glyph_lib、印章遮挡、备选切法闸；这些要另看）。按批汇总。"""
    import re
    import sqlite3
    from .._cv import glyph_db_path
    done = log.consumed_ids("glyphdb_admit")
    con = sqlite3.connect(f"file:{glyph_db_path(db_path)}?mode=ro", uri=True)
    have = {r[0] for r in con.execute("SELECT instance_id FROM admissions")}
    gone = {r[0] for r in con.execute("SELECT instance_id FROM evictions")}
    out = collections.Counter()
    cand: list = []
    n = 0
    for e in log.iter_all():
        if e.id not in done or getattr(e, "kind", "") != "confirm":
            continue
        if str((e.payload or {}).get("level") or "human") != "human" or (e.payload or {}).get("no_glyph_lib"):
            continue
        key = e.target.key or ""
        parts = key.split(":")
        if len(parts) != 4 or re.search(r"\.[1-9]$", key) or (parts[2].isdigit() and int(parts[2]) >= 100000):
            continue
        iid = "v2:" + key
        if iid in have or iid in gone:
            continue
        out[e.batch or "?"] += 1
        cand.append(e)
        n += 1
    return {"已消费但库里没有_合计": n, "按批": dict(out.most_common(30)), "_cand": cand}


def classify(log, table, cand, db_path=None) -> dict:
    """把候选事件放到 glyph.db 的临时副本上跑一遍 glyphdb_admit，按结果归类（副本用完即删，不写库）：
    按设计不入库（原因）／缺字块缓存／没绑上／其他报错／本该入库（真缺口，added）。"""
    import os
    import shutil
    import tempfile
    from .._cv import CONSUMERS, glyph_db_path
    pairs = [(e, d) for e in cand for d in table.destinations(e) if d.consumer == "glyphdb_admit"]
    tmp = tempfile.mkdtemp(prefix="admit_gap_")
    try:
        cp = os.path.join(tmp, "glyph.db")
        shutil.copy(str(glyph_db_path(db_path)), cp)
        res = CONSUMERS["glyphdb_admit"](pairs, db_path=cp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    by = collections.Counter(res.reasons.values())
    skip = collections.Counter(w for _i, w in res.skip_ids)
    cache = sum(1 for m in res.errors if "缓存里没有字块" in m)
    return {"按设计不入库": dict(by), "没绑上": dict(skip), "缺字块缓存": cache,
            "其他报错": len(res.errors) - cache, "本该入库(added)": res.added, "no_products": res.no_products,
            "事件数": len({e.id for e, _ in pairs})}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=6.0)
    ap.add_argument("--classify", action="store_true", help="配合 --consumed：在 glyph.db 临时副本上重跑消费者，按原因归类")
    ap.add_argument("--consumed", action="store_true", help="另查「已消费但库里没有」（读本机 glyph.db，较慢）")
    a = ap.parse_args(argv)
    from .._cv import EventLog, RouteTable, feedback_root
    log = EventLog(feedback_root())
    table = RouteTable.load(log.root / "routes.yaml")
    import json
    r = gap(log, table, a.hours)
    if a.consumed:
        c = consumed_not_in_lib(log)
        cand = c.pop("_cand")
        r["已消费但库里没有"] = c
        if a.classify:
            r["归类"] = classify(log, table, cand)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
