"""对账被「已有人答过又没写重问理由」拦下的张数 → scada 指标行（GM2 12-28；格式同 cut_health.metric_lines，不新开通道）。

tag＝BOOK.<book_id>.<册>.PENDING.REOPEN_BLOCKED；value＝本次对账被拦的张数，detail.cells＝前 20 个格号。
只在对账真跑完时写；没跑就没有这一行，监控侧记「缺」（quality=MISSING），不记 0。突然变多＝有脚本在无理由重开卡。"""
from __future__ import annotations

import json
from pathlib import Path

from . import pending_items as P

SRC = "pending-reconcile"


def metric_line(book_id: str, vol: str, res: dict, ts: str, window: str = "run") -> dict:
    cells = list(res.get(P.BLOCKED_KEY) or [])
    return {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.PENDING.REOPEN_BLOCKED", "value": len(cells), "n": len(cells), "window": window,
            "unit": "count", "quality": "GOOD", "src": SRC, "detail": {"cells": cells[:20]}}


def write(ws: Path, book_id: str, vol: str, res: dict) -> Path:
    """追加到 <工作区>/reports/<书>/_land/reopen_blocked.jsonl（land／pending reconcile 收尾调用；每次对账一行）。"""
    f = Path(ws) / "reports" / book_id / "_land" / "reopen_blocked.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(metric_line(book_id, vol, res, P.now()), ensure_ascii=False) + "\n")
    return f
