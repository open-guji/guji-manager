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


def _jobs_for(ws: str, *, conn=None, now=None) -> tuple[list[PlannedJob], dict]:
    """一个工作区：游标之后的触发 → 合批出单；排除名单与进行中的册在这里筛掉（plan 也会筛，双保险）。"""
    from . import plan, triggers
    cur = L.cursor_get(ws, conn=conn)
    if cur is None:
        return [], {"ws": ws, "skip": "没有游标：首次启用要先 guji recompute cursor-init（取当时中心库 rev），不回捡历史"}
    trig = triggers.since(ws, cur, conn=conn)
    jobs, skipped = [], []
    for j in plan.group(trig, now=now):
        ex = L.excluded(ws, j.vol, conn=conn)
        if ex:
            skipped.append({"vol": j.vol, "why": f"excluded：{ex['reason']}"})
            continue
        b = L.busy(ws, j.vol, conn=conn)
        if b:
            skipped.append({"vol": j.vol, "why": f"busy：{b['state']}（{b['run_id']}）"})
            continue
        jobs.append(j)
    return jobs, {"ws": ws, "cursor": cur, "triggers": len(trig), "skipped": skipped}


def _job_dict(j: PlannedJob) -> dict:
    from . import plan
    d = dataclasses.asdict(j)
    d["ok"] = j.ok()
    try:
        d["submit_argv"] = plan.submit_argv(j) if j.ok() else None
    except NotImplementedError:
        d["submit_argv"] = None
    return d


def once(*, books: list[str] | None = None, dry: bool = True, conn=None, now=None) -> dict:
    """跑一趟，返回摘要。``books`` 是工作区名列表（不给＝游标表里登记过的全部工作区）。"""
    lv = _level()
    out: dict = {"level": lv, "dry": dry, "books": []}
    if lv == "off" and not dry:
        out["note"] = "开关关着（GUJI_RECOMPUTE_LEVEL=off），什么都不做"
        return out
    if books is None:
        books = [r["ws"] for r in L._rows(L.ensure(conn), f'SELECT "ws" FROM {L.CURSOR} ORDER BY "ws"')]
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
