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


def gap(log, table, hours: float = 6.0, now: datetime | None = None) -> dict:
    from ..feedback.auto_admit import pending_pairs, read_skips
    now = now or datetime.now(timezone.utc)
    cut = (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    pend = pending_pairs(log, table).get("glyphdb_admit", [])
    waiting = collections.Counter()
    seen = set()
    for e, _d in pend:
        if e.id in seen or getattr(e, "kind", "") != "confirm":
            continue
        seen.add(e.id)
        if str((e.payload or {}).get("level") or "human") != "human":
            continue
        if str(e.ts or "")[:19] <= cut:
            waiting[e.batch or "?"] += 1
    skipped = collections.Counter(f"{r.get('reason','?')}" for r in read_skips(log).values())
    return {"待入库_按批": dict(waiting), "待入库_合计": sum(waiting.values()), "跳过_按原因": dict(skipped)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=6.0)
    a = ap.parse_args(argv)
    from .._cv import EventLog, RouteTable, feedback_root
    log = EventLog(feedback_root())
    table = RouteTable.load(log.root / "routes.yaml")
    import json
    print(json.dumps(gap(log, table, a.hours), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
