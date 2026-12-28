# -*- coding: utf-8 -*-
"""guji policy show <书>：这本书的行为由哪些性质、哪条规则得出；guji policy lint：查重复、查过期、查矛盾（GM3 12-27，计划 P2）。

用法：guji policy show 汉书            # 书名或书 id；列性质（出处、日期）、各行为取值和命中的规则
      guji policy show --all           # 所有已登记书的行为汇总
      guji policy lint [--scan-code]   # 退出码 1＝有 error（重复、过期、缺出处、未登记行为键）；--scan-code 另列代码里写死的书 id
      guji policy near 汉书 日曰 [己已 …] [--vol 01] [-w 书仓]   # 一对字在这本书里最终怎么判、每个值出自哪层、缺什么（near_policy）；缺省从中心库只读取配置
      guji policy near 汉书 --all --out 汉书.tsv               # 全部登记字对各一行（每本约半分钟）
      guji policy near-share           # 三史各存一份的共用模型是不是还一致；退出码 1＝不一致或有书缺
"""
from __future__ import annotations

import json
import sys

from . import book_policy as P


def add_parser(sub):
    p = sub.add_parser("policy", help="书性质表／规则表：show 看某书行为由何得出，lint 查重复与过期")
    p.add_argument("action", choices=["show", "lint", "exceptions", "near", "near-share"])
    p.add_argument("who", nargs="?", metavar="book", help="show／near：书名或书 id")     # 不叫 book：总入口见到 book 参数就强制 -w，本命令不用工作区
    p.add_argument("pairs", nargs="*", help="near：字对，如 日曰 己已")
    p.add_argument("--vol", help="near：看哪一册的配置（缺省第一册）")
    p.add_argument("-w", "--workspace", help="near：本机书仓目录（读本机数据目录，能多看到套书缺省那层；缺省从中心库只读取）")
    p.add_argument("--out", help="near --all：写到这个 TSV")
    p.add_argument("--all", action="store_true", help="show：全部已登记的书；near：全部登记字对")
    p.add_argument("--json", action="store_true")
    p.add_argument("--scan-code", action="store_true", help="lint：另列代码里写死的书 id")
    return p


def _show(args, out) -> int:
    books, rules = P.load()
    targets = list(books) if args.all else [args.who]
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


NEAR_COLS = ("字对", "判法", "登记组", "关系", "按文意", "第四步字组流程", "按对分类器", "缺", "提醒")


def near_row(r: dict) -> list[str]:
    flow = "、".join(f"{g}（{x['group_flow']['from']}）" for g, x in r["by_group"].items() if x["group_flow"]["value"])
    c = r["pair_clf"]
    clf = "" if not c or c["tier"] is None else f"{'归文意' if c['tier'] == 'context' else '档' + str(c['tier'])}：{'／'.join(t + (w or '只留证据') for t, w in c['when_top'].items())}"
    return [r["pair"], r["verdict"], "、".join(r["groups"]), r["relation"]["value"], (r["mixed"] or {}).get("value", ""), flow, clf,
            "；".join(r["missing"]), "；".join(r["warnings"])]


def near_text(r: dict) -> list[str]:
    """一对字的解释，给人看。"""
    L = [f"「{r['pair'][0]}」「{r['pair'][1]}」：{r['verdict']}", f"  关系　{r['relation']['value']}　←{r['relation']['from']}（组 {'、'.join(r['groups']) or '无'}）"]
    if r["mixed"]:
        L.append(f"  按文意　{r['mixed']['value']}　←{r['mixed']['from']}")
    if r["codepoint"]["merged"]:
        L.append(f"  码位　两形都写成「{r['codepoint']['to']}」　←本书码位表")
    if r["carved"]:
        L.append("  刻形　书层登记为按刻形录的字对")
    for g, x in r["by_group"].items():
        L.append(f"  组 {g}（{x['type']}）")
        L += [f"    {n}　{v['value']}　←{v['from']}" for n, v in x["handling"].items() if v["value"] not in (None, [], ())]
        L.append(f"    第四步字组流程　{'进' if x['group_flow']['value'] else '不进'}　←{x['group_flow']['from']}")
        if x["provisional"] and x["provisional"]["active"]:
            v = x["provisional"]
            L.append(f"    暂归一　拆不开时放成「{v['to']}」　" + (f"{v['expires']} 到期{'（已过期）' if v['overdue'] else ''}　←{v['by']}：{v['basis']}" if v["expires"] else "没登记到期日"))
        c = x["context"]
        if c.get("used"):
            L.append(f"    文意　小模型：{c['small_model'] or '无'}；大模型在线问：{'开' if c['llm'] else '不问'}")
        L += [f"    识字附带方法　{m['method']}{'' if m['allowed'] else '（登记表不许，跳过）'}　←{m['from']}" for m in x["near_methods"]]
    c = r["pair_clf"]
    if c:
        L.append(f"  按对分类器　{near_row(r)[6] or '没有这一对'}　←{c['from']}；文件 {c['model']} 在{c['where'] or '哪层都没有'}")
    for name, cells in (("多数票", r["release"]["cells"]), ("两路", r["release"]["two"])):
        for ch, rec in cells.items():
            L.append(f"  文意放行·{name}·判「{ch}」　" + "；".join(f"{k}：{'放' if v is None else '不放（' + v + '）'}" for k, v in rec.items()))
    L += [f"  缺　{m}" for m in r["missing"]] + [f"  提醒　{w}" for w in r["warnings"]]
    return L


def _near(args, out) -> int:
    import os
    import tempfile
    from pathlib import Path
    from . import near_policy as NP
    if not args.who or not (args.pairs or args.all):
        print("near 要给书名／书 id 和字对，或 --all", file=sys.stderr)
        return 2
    try:
        bid = NP.book_id_of(args.who)
    except KeyError:
        print(f"认不出这本书：{args.who}（给性质表里登记过的书名，或书 id）", file=sys.stderr)
        return 2
    if any(len(p) != 2 or p[0] == p[1] for p in args.pairs):
        print("字对要写成两个不同的字，如 日曰", file=sys.stderr)
        return 2

    def work(vol) -> int:
        bv = NP.BookView(bid, vol)
        res = NP.table(bv) if args.all else [NP.resolve(bv, *p) for p in args.pairs]
        for n in bv.notes:
            print(f"注意：{n}", file=sys.stderr)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1, default=str), file=out)
        elif args.all:
            fh = open(args.out, "w", encoding="utf-8") if args.out else out
            try:
                print("\t".join(NEAR_COLS), file=fh)
                for r in res:
                    print("\t".join(near_row(r)), file=fh)
            finally:
                if args.out:
                    fh.close()
                    print(f"{len(res)} 对 → {args.out}", file=out)
        else:
            print(f"== {args.who}（{bid}）册 {vol}", file=out)
            for r in res:
                print("\n".join(near_text(r)), file=out)
        return 0
    if args.workspace:
        from ._cv import data_root
        old = os.environ.get("GUJI_WORKSPACE")
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).expanduser().resolve())
        try:
            vol = args.vol or min((p.stem for p in (Path(data_root()) / "books").glob("*.yaml")), default=None)
            if vol is None:
                print("本机数据目录里没有册配置：先 guji db pull", file=sys.stderr)
                return 2
            return work(vol)
        finally:
            os.environ.pop("GUJI_WORKSPACE", None) if old is None else os.environ.__setitem__("GUJI_WORKSPACE", old)
    with tempfile.TemporaryDirectory(prefix="near-policy-") as home:
        try:
            vol = NP.central_snapshot(bid, Path(home), args.vol)
        except KeyError as e:
            print(e.args[0], file=sys.stderr)
            return 2
        with NP.book_env(Path(home), bid):
            return work(vol)


def _near_share(args, out) -> int:
    from . import book_policy, near_policy as NP
    nm = {v: k for k, v in book_policy.names().items()}
    bad = 0
    for series, books in NP.shared_books().items():
        d = NP.shared_drift(NP.central_shas(books), books)
        for p, by in d["diff"].items():
            bad += 1
            print(f"不一致 {series} {p}：" + "；".join(f"{s[:8]}＝{'、'.join(nm.get(b, b) for b in bs)}" for s, bs in by.items()), file=out)
        for p, bs in d["absent"].items():
            bad += 1
            print(f"缺 {series} {p}：{'、'.join(nm.get(b, b) for b in bs)}", file=out)
        print(f"{series}：一致 {len(d['same'])} 个文件，不一致 {len(d['diff'])}，有书缺 {len(d['absent'])}", file=out)
    return 1 if bad else 0


def run(args, out=None) -> int:
    out = out or sys.stdout
    if args.action == "near":
        return _near(args, out)
    if args.action == "near-share":
        return _near_share(args, out)
    if args.action == "show":
        return _show(args, out)
    if args.action == "exceptions":
        from . import exceptions_reg as X
        for r in X.mechanisms():
            print(f"{r['键']}\t{r['机制']}\t{r['类型']}\t{r['书']}\t{r['册']}\t到期 {r['到期']}\t{r['核实'] or '已核'}\t{r['覆盖对象']}", file=out)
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
