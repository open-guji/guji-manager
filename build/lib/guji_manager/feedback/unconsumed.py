"""近期人裁事件里路由表要它去、却还没被消费者记账的（批次, 消费者）——`guji db sync` 的提醒与 `collect` 的补 route。

原在 `cli_db.py`（`unconsumed_report`／`unconsumed_warning`），12-07 挪到这里：领域代码（`collect`）不再 import CLI 模块；
`cli_db` 里旧名照旧可用。
"""
from __future__ import annotations

import os
from pathlib import Path


def unconsumed_report(ws_dir: Path, days: float | None = None) -> dict[tuple[str, str], int]:
    """近 ``days`` 天（缺省 ``GUJI_SYNC_UNCONSUMED_DAYS`` 或 7）的人裁事件里，路由表要它去、却还没记账的
    （批次, 消费者）→ 条数。只读：不跑消费者。

    11-20 痛点 K2／K7：手写批次漏 route（H-unrec-1113a 七天没进排除名单）、撤库事件因本机缺包没消费，
    sync 都返回成功、什么也不说。读不了就返回空，不挡 sync。"""
    from datetime import datetime, timedelta, timezone
    from .._cv import CONSUMERS, EventLog, RouteTable, feedback_root
    days = float(os.environ.get("GUJI_SYNC_UNCONSUMED_DAYS") or 7) if days is None else days
    os.environ["GUJI_WORKSPACE"] = str(ws_dir)
    try:
        log = EventLog(feedback_root())
        table = RouteTable.load(log.root / "routes.yaml")
        cut = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        evs = [e for e in log.iter_all() if (e.ts or "") >= cut]
    except Exception:  # noqa: BLE001
        return {}
    # 放行格回库的机器 confirm（`lib_backfill`）入库时已直接进库并给 glyphdb_admit 记账，别的去处故意不走：
    # gold_add／crop_exclude 不认 confirm，product_invalidate 会把整册 seed_admit 判过期。不算漏（汉书 01，GM2 11-28）
    from .consumers import _is_backfill
    evs = [e for e in evs if not (getattr(e, "kind", None) and _is_backfill(e))]
    out: dict[tuple[str, str], int] = {}
    dests = {e.id: table.destinations(e) for e in evs}
    for consumer in CONSUMERS:
        mine = [e for e in evs if any(d.consumer == consumer for d in dests[e.id])]
        if not mine:
            continue
        from .relevel_consume import carried_ids
        done = set(log.consumed_ids(consumer)) | carried_ids(log, mine, consumer)     # 新行认旧号：旧号已记的不算漏
        for e in mine:
            if e.id not in done:
                out[(e.batch, consumer)] = out.get((e.batch, consumer), 0) + 1
    return out


def unconsumed_warning(ws_dir: Path) -> str | None:
    rep = unconsumed_report(ws_dir)
    if not rep:
        return None
    rows = sorted(rep.items(), key=lambda kv: -kv[1])
    lines = [f"  {b}  {c}  {n} 条" for (b, c), n in rows[:12]]
    more = f"\n  …另有 {len(rows) - 12} 组" if len(rows) > 12 else ""
    batches = " ".join(sorted({b for (b, _), _ in rows}))[:300]
    return ("⚠️  近期有人裁事件还没被消费者处理（漏 route，或本机缺产物包没消费成）：\n" + "\n".join(lines) + more +
            f"\n  补跑：guji events route <批次>（缺包的先 guji products pack fetch <册>）；批次：{batches}")
