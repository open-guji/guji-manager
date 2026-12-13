"""``guji decision``：文本决定（text_decision）的命令行，薄封装 ``decisions_client``（规则在 Worker）。

    guji decision list  <ws> [--book B] [--u N] [--level human] [--unconfirmed] [--limit N]
    guji decision count <ws> [--book B]                 # 按级别数条数（对账用）
    guji decision to-land <ws> <book>                   # 已确定、未落地
    guji decision consumed <ws> <ver> <id> [<id> ...]   # 落到 dev 之后标记
    guji decision pull <ws> [--full]                    # 中心库 → 本机 decisions/<册>.jsonl（cv 读的缓存；db pull 也会做）
    guji decision push <ws>                             # 本机 decisions/pending → 中心库（db push 也会做）
    guji decision from-events <ws> <事件文件…> [--dry-run]   # 旧写法的出口：feedback/events/*.jsonl 里的 confirm 行交 text_decision 并从文件拿掉（db push 因此拒收时跑）
    guji decision submit <ws> <book> --u N --kind confirm --value 字 --cell-key 册:页:列:行 --by 名 [--model]   # 脚本写一条
"""
from __future__ import annotations

import json
from collections import Counter

from .decisions_client import DecisionsClient


def add_parser(sub):
    p = sub.add_parser("decision", help="文本决定 text_decision：列、数、待落地、标记已落地、写一条（薄封装 Worker /v1/decision/*）")
    p.add_argument("action", choices=["list", "count", "to-land", "consumed", "submit", "pull", "push", "from-events"])
    p.add_argument("args", nargs="*", help="list/count：<ws>；to-land：<ws> <book>；consumed：<ws> <ver> <id…>；submit：<ws> <book>")
    p.add_argument("--branch", default="main")
    p.add_argument("--book")
    p.add_argument("--u", type=int)
    p.add_argument("--level")
    p.add_argument("--unconfirmed", action="store_true")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--kind", default="confirm")
    p.add_argument("--value", default="")
    p.add_argument("--by", default="manager")
    p.add_argument("--full", action="store_true", help="pull：不看上次进度，整表重取")
    p.add_argument("--cell-key", help="submit：单字决定必带（Worker v0.1.33 起缺则 400），如 02:51:2:3")
    p.add_argument("--model", action="store_true", help="submit：以模型身份写（level=ai）")
    p.add_argument("--dry-run", action="store_true", help="from-events：只数不写")
    return p


def cmd_decision(args) -> int:
    dc = DecisionsClient(branch=args.branch)
    a = args.args
    if args.action == "list":
        n = 0
        for d in dc.iter(a[0], book=args.book, u=args.u, level=args.level, confirmed=False if args.unconfirmed else None):
            print(json.dumps(d, ensure_ascii=False))
            n += 1
            if n >= args.limit:
                break
    elif args.action == "count":
        c = Counter((d["level"], d["confirmed"]) for d in dc.iter(a[0], book=args.book))
        for (lv, ok), n in sorted(c.items()):
            print(f"{lv}\t{'已确定' if ok else '未确定'}\t{n}")
        print(f"合计\t{sum(c.values())}")
    elif args.action == "to-land":
        for d in dc.to_land(a[0], a[1]):
            print(json.dumps(d, ensure_ascii=False))
    elif args.action == "consumed":
        print(dc.mark_consumed(a[0], a[2:], a[1]))
    elif args.action == "from-events":
        from . import decisions_sync
        print(json.dumps(decisions_sync.divert_event_files(a[0], a[1:], branch=args.branch, client=dc, dry_run=args.dry_run), ensure_ascii=False))
    elif args.action in ("pull", "push"):
        from pathlib import Path
        from . import decisions_sync
        res = (decisions_sync.pull(Path("."), a[0], branch=args.branch, client=dc, full=args.full) if args.action == "pull"
               else decisions_sync.push_pending(Path("."), a[0], branch=args.branch, client=dc))
        print(json.dumps(res, ensure_ascii=False))
    else:
        d = dc.submit(a[0], a[1], u=args.u, kind=args.kind, value=args.value, cell_key=args.cell_key, by=args.by, caller_kind="model" if args.model else "script")
        print(json.dumps(d, ensure_ascii=False))
    return 0


COMMANDS = {"decision": (add_parser, cmd_decision)}
