#!/usr/bin/env python3
"""只读：列出某本书工作区里「路由表要它去、却还没记账」的人裁事件（批次、消费者、条数、事件类型）。

不跑 route、不写库（db pull 只是把中心库拉到本地副本）。用法：python scripts/scan_unconsumed.py <书ID> [--days N] [--ws-root DIR]
输出 TSV：书ID 批次 消费者 条数 事件类型。"""
import argparse, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_all as C  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("--days", type=float, default=3650)
    ap.add_argument("--ws-root", default=str(Path.home() / "ws"))
    a = ap.parse_args()
    ws_id, dir_name = C.ws_index()[a.book]
    env = dict(os.environ)
    ws = C.ensure_workspace(Path(a.ws_root), ws_id, dir_name, env)
    from guji_manager.cli_db import unconsumed_report
    from guji_manager._cv import EventLog, RouteTable, feedback_root
    rep = unconsumed_report(ws, days=a.days)
    os.environ["GUJI_WORKSPACE"] = str(ws)
    log = EventLog(feedback_root())
    kinds: dict[str, Counter] = {}
    for e in log.iter_all():
        kinds.setdefault(e.batch, Counter())[e.kind] += 1
    print("书ID\t批次\t消费者\t条数\t该批事件类型")
    for (batch, consumer), n in sorted(rep.items()):
        k = "、".join(f"{x}×{c}" for x, c in kinds.get(batch, Counter()).most_common(6))
        print(f"{a.book}\t{batch}\t{consumer}\t{n}\t{k}")
    if not rep:
        print(f"{a.book}\t（无未消费）\t\t0\t")
    return 0


if __name__ == "__main__":
    sys.exit(main())
