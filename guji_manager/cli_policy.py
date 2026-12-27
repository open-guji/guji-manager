# -*- coding: utf-8 -*-
"""guji policy show <书>：这本书的行为由哪些性质、哪条规则得出；guji policy lint：查重复、查过期、查矛盾（GM3 12-27，计划 P2）。

用法：guji policy show 汉书            # 书名或书 id；列性质（出处、日期）、各行为取值和命中的规则
      guji policy show --all           # 所有已登记书的行为汇总
      guji policy lint [--scan-code]   # 退出码 1＝有 error（重复、过期、缺出处、未登记行为键）；--scan-code 另列代码里写死的书 id
"""
from __future__ import annotations

import json
import sys

from . import book_policy as P


def add_parser(sub):
    p = sub.add_parser("policy", help="书性质表／规则表：show 看某书行为由何得出，lint 查重复与过期")
    p.add_argument("action", choices=["show", "lint", "exceptions"])
    p.add_argument("book", nargs="?", help="show：书名或书 id")
    p.add_argument("--all", action="store_true", help="show：全部已登记的书")
    p.add_argument("--json", action="store_true")
    p.add_argument("--scan-code", action="store_true", help="lint：另列代码里写死的书 id")
    return p


def _show(args, out) -> int:
    books, rules = P.load()
    targets = list(books) if args.all else [args.book]
    if not targets or targets == [None]:
        print("show 要给书名／书 id，或 --all", file=sys.stderr)
        return 2
    res = []
    for t in targets:
        try:
            res.append(P.explain(t, books, rules))
        except KeyError:
            print(f"性质表里没有登记这本书：{t}（未登记＝全缺省＝最严，不是错）", file=out)
            return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1), file=out)
        return 0
    for r in res:
        print(f"== {r['name']}（{r['id']}）", file=out)
        for k, tv in r["traits"].items():
            extra = "".join(f"；{x}={tv[x]}" for x in ("exit_condition", "expires", "status") if tv.get(x))
            print(f"  性质 {k}={tv['value']}  出处：{tv['source']}（{tv['date']}）{extra}", file=out)
        for k, v in r["behavior"].items():
            via = "、".join(r["why"].get(k, [])) or "缺省"
            print(f"  行为 {k}={v}  ←{via}", file=out)
    return 0


def run(args, out=None) -> int:
    out = out or sys.stdout
    if args.action == "show":
        return _show(args, out)
    if args.action == "exceptions":
        from . import exceptions_reg as X
        for r in X.load():
            print(f"{r.get('编号') or '-'}\t{r.get('机制')}\t{r.get('书')}\t{r.get('册')}\t到期 {r.get('到期')}\t{r.get('状态')}\t{r.get('覆盖对象')}", file=out)
        res = X.lint()
        for e in res["error"]:
            print("ERROR", e, file=out)
        return 1 if res["error"] else 0
    res = P.lint(scan_code=args.scan_code)
    from . import exceptions_reg as X
    xr = X.lint()
    res = {"error": res["error"] + xr["error"], "warn": res["warn"] + xr["warn"]}
    for e in res["error"]:
        print("ERROR", e, file=out)
    for w in res["warn"]:
        print("warn ", w, file=out)
    print(f"{len(res['error'])} error，{len(res['warn'])} warn", file=out)
    return 1 if res["error"] else 0


def _cmd(args):
    sys.exit(run(args))


COMMANDS = {"policy": (add_parser, _cmd)}
