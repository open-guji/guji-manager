"""W6／W7 定时一趟（GM2 本线）：认页 → 出单 →（B）交单 →（C）读闸、标 main、land、读回、写账。

按 ``recompute.level()`` 走到哪一级为止：

- ``off``：什么都不做（缺省）；
- ``A``：只出单（``plan``），**不写账、不动游标**，结果打印／存 JSON 供影子对照；
- ``B``：出单后交单、写账（planned→submitted）、游标前移；读执行结果到 gated 为止（W6 后半）；
- ``C``：闸全过标 main、入账、land、读回（W7）。

``dry=True`` 时任何级别都按 A 走（只出单）。各书升到 cv v0.10.32 前不开 B／C（Book 12-03）。
认页（``triggers``）、出单（``plan``）、闸（``gates``）由并行会话实现；本模块只编排，不重复它们的口径。
"""
from __future__ import annotations

import dataclasses
import sys

from . import at_least, level as _level
from . import ledger as L
from .model import PlannedJob


def _jobs_for(ws: str, *, conn=None, now=None, upto: int | None = None) -> tuple[list[PlannedJob], dict]:
    """一个工作区：游标之后到 ``upto``（缺省本书最新 rev）的触发 → 合批出单。

    排除名单在认页时筛（``triggers.scan`` 的 exclude）；进行中的册、静默窗口未过的册在合批时挡下（``plan.group`` 的
    busy／held）；被挡的事件不丢：游标只在 B 级以上、且这一趟所有册都出了单或确认不用出时才前移（W6 后半）。"""
    from . import plan, triggers
    if conn is None:
        from ..datastore.connect import connect
        conn = connect()
    cur = L.cursor_get(ws)
    if cur is None:
        return [], {"ws": ws, "skip": "没有游标：首次启用先 guji recompute cursor-init（取当时中心库 rev），不回捡历史"}

    def excluded(vol):
        r = L.excluded(ws, vol)
        return (r or {}).get("reason") or ("排除名单" if r else None)
    sc = triggers.scan(conn, ws, cur, upto, exclude=excluded)
    trig = sc.triggers
    held: dict = {}
    rev_at = triggers.rev_times(conn, ws, [t.rev for t in trig]) if trig else {}
    jobs = plan.group(trig, now=now, busy=lambda b, v: L.busy(b, v), rev_at=rev_at, held=held,
                      rev_from=sc.rev_from, rev_to=sc.rev_to)
    info = {"ws": ws, "cursor": cur, "upto": sc.rev_to, "triggers": len(trig),
            "skipped": [{"vol": v, "why": w} for v, w in sorted(sc.skipped.items())],
            "held": [{"vol": v, "why": w} for (_, v), w in sorted(held.items())],
            "leftovers": sc.leftovers, "notes": sc.notes}
    return jobs, info


def _job_dict(j: PlannedJob) -> dict:
    from . import plan
    d = dataclasses.asdict(j)
    d["ok"] = j.ok()
    d["command"] = plan.command(j) if j.ok() else None
    return d


def once(*, books: list[str] | None = None, dry: bool = True, conn=None, now=None) -> dict:
    """跑一趟，返回摘要。``books`` 是工作区名列表（不给＝游标表里登记过的全部工作区）。"""
    lv = _level()
    out: dict = {"level": lv, "dry": dry, "books": []}
    if lv == "off" and not dry:
        out["note"] = "开关关着（GUJI_RECOMPUTE_LEVEL=off），什么都不做"
        return out
    if books is None:
        books = [r["ws"] for r in L._rows(L.ensure(None), f'SELECT "ws" FROM {L.CURSOR} ORDER BY "ws"')]
    for ws in books:
        jobs, info = _jobs_for(ws, conn=conn, now=now)
        info["jobs"] = [_job_dict(j) for j in jobs]
        out["books"].append(info)
        if dry or not at_least("B"):
            continue
        raise NotImplementedError("B 级交单（W6 后半）还没做：等 W1／W2 回放验收后再接")
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    p = argparse.ArgumentParser(prog="python -m guji_manager.recompute.loop")
    p.add_argument("--books", nargs="*")
    p.add_argument("--live", action="store_true", help="按开关级别真做（缺省只出单）")
    p.add_argument("--out", default=None, help="摘要另存 JSON")
    a = p.parse_args(argv)
    res = once(books=a.books, dry=not a.live)
    txt = json.dumps(res, ensure_ascii=False, indent=1, default=str)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
