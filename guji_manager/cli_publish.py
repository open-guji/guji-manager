# -*- coding: utf-8 -*-
"""`guji publish-batch <书ID> <册…>`：带节流、可重复调用的网站发站入口（GM4 12-06）。

背景：定时发站脚本放在会话本机、容器一重启就丢（12-05 两次）。这里把「到点才发」改成「谁来调都行、幂等」：
最近一次 proofing-sync 距今不足 --min-gap-hours（缺省 3，发站节流）就不发、打印下次可发时间并退出 3；
够了就并成一次 proofing-sync（`swap.publish_batch`，串行等空闲、被取消重发）。册号可用 --from-file 放在文件里
（一行一个或逗号分隔），发成功才清掉；常驻的定时任务（如收单 tick）每轮调一次即可，不丢请求。
退出码：0 发成或没东西可发；1 发站失败；3 节流未到。"""
from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def add_parser(sub) -> None:
    p = sub.add_parser("publish-batch", help="带节流的网站发站（可重复调用；册号可放文件）")
    p.add_argument("text_id", help="书 ID（如 995ejelvk0）")
    p.add_argument("books", nargs="*", help="册号（如 054 055）")
    p.add_argument("--from-file", help="册号文件（一行一个或逗号分隔），发成功后清空")
    p.add_argument("--min-gap-hours", type=float, default=3.0, help="距上次 proofing-sync 至少几小时（缺省 3）")
    p.add_argument("--dry-run", action="store_true", help="只看会不会发、发哪些册")


def _books(a) -> list[str]:
    out = [b for b in a.books]
    if a.from_file and Path(a.from_file).is_file():
        for line in Path(a.from_file).read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue                      # 注释行整行跳过
            out.extend(t for t in line.replace(",", " ").split() if t)
    seen = []
    for b in out:
        if b not in seen:
            seen.append(b)
    return seen


def last_run_age_hours(runs: list[dict], now: float | None = None) -> float | None:
    """最近一次 run（任何状态）距今小时数；没有 run 返回 None。"""
    now = now or time.time()
    ts = []
    for r in runs:
        c = r.get("createdAt")
        if c:
            ts.append(datetime.strptime(c, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    return (now - max(ts)) / 3600 if ts else None


def cmd_publish_batch(a) -> int:
    from .swap import _proofing_runs, publish_batch
    books = _books(a)
    if not books:
        print("没有要发的册")
        return 0
    from .textid import require_text_id
    a.text_id = require_text_id(a.text_id, what="书 ID")
    age = last_run_age_hours(_proofing_runs())
    if age is not None and age < a.min_gap_hours:
        nxt = datetime.fromtimestamp(time.time() + (a.min_gap_hours - age) * 3600, tz=timezone.utc)
        print(f"节流：上次 proofing-sync 在 {age:.1f} 小时前，不足 {a.min_gap_hours:g} 小时；下次可发 {nxt:%Y-%m-%d %H:%MZ}"
              f"（册：{' '.join(books)}）", file=sys.stderr)
        return 3
    if a.dry_run:
        print(f"会发：{a.text_id} {' '.join(books)}（上次 {'无' if age is None else f'{age:.1f} 小时前'}）")
        return 0
    concl = publish_batch(books, a.text_id)
    print(f"proofing-sync：{concl}（{' '.join(books)}）")
    if concl == "success":
        if a.from_file and Path(a.from_file).is_file():
            keep = [ln for ln in Path(a.from_file).read_text(encoding="utf-8").splitlines() if ln.lstrip().startswith("#")]
            Path(a.from_file).write_text("".join(ln + "\n" for ln in keep), encoding="utf-8")   # 清册号、留注释
        return 0
    return 1


COMMANDS = {"publish-batch": (add_parser, cmd_publish_batch)}
