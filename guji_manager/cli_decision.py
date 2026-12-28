"""``guji decision``：文本决定（text_decision）的命令行，薄封装 ``decisions_client``（规则在 Worker）。

    guji decision list  <ws> [--book B] [--u N] [--level human] [--unconfirmed] [--limit N]
    guji decision count <ws> [--book B]                 # 按级别数条数（对账用）
    guji decision to-land <ws> <book>                   # 已确定、未落地
    guji decision consumed <ws> <ver> <id> [<id> ...]   # 落到 dev 之后标记
    guji decision pull <ws> [--full]                    # 中心库 → 本机 decisions/<册>.jsonl（cv 读的缓存；db pull 也会做）
    guji decision push <ws>                             # 本机 decisions/pending → 中心库（db push 也会做）
    guji decision consumed-sweep <书ID> [--apply] [--vols 册,册] [--legacy] [--ai]   # 待落地的决定同 book-text 现文本逐格比，一致的标 consumed（land-web 落完字自己会标，这是补标）
    guji decision ai-gap <书ID…> [--vols 册,册] [--out f.json]              # 只读：AI 放行格数／漏落进 book-text 格数（按 seq 拉 ai／human／reader 行到本机再算）
    guji decision consumed-audit <书ID> [--reset] [--vols 册,册]            # 兜底核对：标了 consumed 的格 book-text 里是不是真是那个字（--reset 撤回对不上的标记）
    guji decision from-events <ws> <事件文件…> [--dry-run]   # 旧写法的出口：feedback/events/*.jsonl 里的 confirm 行交 text_decision 并从文件拿掉（db push 因此拒收时跑）
    guji decision exclusions <ws> [--apply] [--add] [--by-key]   # 排除名单对账：同格最新人裁字裁撤掉较早的图片格／非字／破损排除行（缺省只演练）
    guji decision reanchor <ws> <旧id…> [--apply]   # 给已有人裁补 source_rev 另写一份（新 id <旧id>~ra），不改字／level／时间；缺省演练
    guji decision from-artifact <ws> <点选表.tsv> [--apply]   # 用户在 artifact 页点选 → 人裁（必带页面链接＋点选记录；缺省演练）
    guji decision submit <ws> <book> --u N --kind confirm --value 字 --cell-key 册:页:列:行 --by 名 [--model]   # 脚本写一条
"""
from __future__ import annotations

import json
import sys
from collections import Counter

from .decisions_client import DecisionsClient


def add_parser(sub):
    p = sub.add_parser("decision", help="文本决定 text_decision：列、数、待落地、标记已落地、写一条（薄封装 Worker /v1/decision/*）")
    p.add_argument("action", choices=["list", "count", "to-land", "consumed", "submit", "pull", "push", "from-events", "follow", "consumed-sweep", "consumed-audit", "ai-gap", "exclusions", "from-artifact", "reanchor", "text-audit", "land-gate-daily"])
    p.add_argument("args", nargs="*", help="list/count：<ws>；to-land：<ws> <book>；consumed：<ws> <ver> <id…>；submit：<ws> <book>")
    p.add_argument("--branch", default="main")
    p.add_argument("--expect", type=int, help="from-artifact：点选页导出的点选条数，表行数对不上就拒写（防点了没写）")
    p.add_argument("--none-tsv", help="from-artifact：整簇／聚类判页里点了「都不是／看不清」的格（列：册:页:列:格、u、点选、被否字或现字在本族、ts[UTC]、可带 ws）；写完人裁后查有没有放回待审，漏挂>0 退出码 3、读不到书文 4")
    p.add_argument("--none-count", type=int, help="from-artifact：没有「都不是／看不清」点选时显式写 0（不给 --none-tsv 又不写 0，写库前拒，防整簇页的「都不是」悄悄丢）")
    p.add_argument("--since", help="text-audit：从这个时间起的提交（git --since 写法，缺省 7 days ago）")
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
    p.add_argument("--dry-run", action="store_true", help="from-events／push：只数不写（其余子命令不支持，给了直接报错）")
    p.add_argument("--apply", action="store_true", help="consumed-sweep：真标（缺省只演练，只数）")
    p.add_argument("--ai", action="store_true", help="consumed-sweep：连 AI 级放行一起查，只读提醒（强制不标；看 waiting＝推库后没落进 book-text 的 AI 放行，补落走 land-web --include-ai）")
    p.add_argument("--out", help="ai-gap：完整结果（含漏落明细）写到这个 json")
    p.add_argument("--fill-ids", help="ai-gap：空位可补的决定行 id 写到这个文件")
    p.add_argument("--reviewed-list", help="ai-gap：已复核批干跑清单（tsv）")
    p.add_argument("--skip-vols", help="ai-gap／consumed-sweep --ai：跳过这些册（暂缓册，逗号分隔）")
    p.add_argument("--revoked-dir", action="append", default=[], help="ai-gap／consumed-sweep --ai：已撤放行存档目录")
    p.add_argument("--orphans", action="store_true", help="consumed-sweep：另报「标 superseded 却没有更新人裁」的行数（只读，读不全的册报 missing）")
    p.add_argument("--reset-orphans", action="store_true", help="consumed-sweep --apply：撤掉上面那类标记（让它重新待落地，仍走落字守卫／停落）")
    p.add_argument("--reset", action="store_true", help="consumed-audit：把对不上的 consumed 标记撤回")
    p.add_argument("--legacy", action="store_true", help="consumed-sweep：存量（consumed 为空）也比、也标；配 --apply 必须带 --ticket（12-13/14 整批标 superseded 的教训，GM4 12-28）")
    p.add_argument("--ticket", help="consumed-sweep --legacy --apply 必填：Jira 卡号或原因（写进输出，留痕）")
    p.add_argument("--vols", help="consumed-sweep／audit：只看这些册（逗号分隔）")
    p.add_argument("--add", action="store_true", help="exclusions：也报告「最新人裁是图片格／非字／破损，名单里却没有行」的格（只报告）")
    p.add_argument("--u-file", help="follow：u 清单（每行一个 u，tab／逗号后可有备注）")
    p.add_argument("--batch", help="follow：只标这个批名的人裁行")
    p.add_argument("--by-key", action="store_true", help="exclusions：来源事件没有 u、只能按格号对的也撤（缺省只列待核）")
    return p


#: 支持 --dry-run 的子命令；其余收到 --dry-run 一律报错（12-23 04:05Z push 没传干跑、真推了 988g25ri0x 3 条）
DRY_RUN_ACTIONS = ("from-events", "push")


def _none_declared(args, table: str) -> int:
    """from-artifact 写库前：「都不是／看不清」点选有没有交代（GM4 12-25；cl-1208 的 53 格就是没交代而漏）。返回这类点选条数。
    给了 --none-tsv 就数它的行；否则必须 --none-count 0。再核 --expect＝字点选行数＋这类行数，对不上报「有 N 格没交代」。"""
    from . import artifact_human
    if args.none_tsv:
        from .ops.none_vote_check import votes_from_tsv
        n = len(votes_from_tsv(args.none_tsv))
    elif args.none_count is not None:
        n = args.none_count
        if n:
            raise SystemExit("--none-count 只能写 0；有「都不是／看不清」点选就给 --none-tsv")
    else:
        raise SystemExit("✗ 没交代「都不是／看不清」：页上点了这两项的格要用 --none-tsv 交一张表（挂待审），确实没有就显式写 --none-count 0\n  例：guji decision from-artifact <ws> 点选表.tsv --none-count 0 --apply   （有就 --none-tsv 都不是看不清.tsv；表由 check_cluster.py --none-out 出）")
    if args.expect is not None:
        got = len(artifact_human.read_table(table)) + n
        if got != args.expect:
            raise SystemExit(f"✗ 点选页导出 {args.expect} 条，字点选 {got - n} ＋「都不是／看不清」{n} ＝ {got}：有 {abs(args.expect - got)} 格没交代，先补全再写")
    return n


def _text_audit(args, dc, a) -> int:
    """text-audit <book-text 本地克隆> <ws…> [--since 日期] [--out json]：近期改了字的书文提交里，哪些格在中心库找不到同字裁定（只读，过渡期检查）。"""
    import time
    from pathlib import Path
    from . import text_change_audit as TA
    from .charnorm import required_norm
    repo, wss = Path(a[0]), set(a[1:])
    if not wss:
        raise SystemExit("text-audit <book-text 本地克隆> <ws…>")
    rows_by: dict[str, list] = {}

    def rows_for(ws, vol):
        if ws not in wss:
            return None
        if ws not in rows_by:
            rr, since = [], 0
            while True:
                page, since, more = dc.rows_page(ws, since_seq=since, limit=1000)
                rr += [r for r in page if r.get("kind") == "confirm" and r.get("u") not in (None, "")]
                if not more:
                    break
                time.sleep(0.2)
            rows_by[ws] = rr
        return [r for r in rows_by[ws] if str(r.get("cell_key") or "").split(":", 1)[0] in (vol, vol.lstrip("0") or "0", vol.zfill(3))]

    def same_for(ws, vol):
        from .datastore.workcopy import central_data_dir
        return required_norm(central_data_dir(ws, args.branch or "main"), vol).same       # 该有的码位表读不到抛 NormMissing，不退字面比

    res = TA.scan(repo, args.since or "7 days ago", rows_for, same_for)
    print(json.dumps(res["paths"], ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if res["bad"] else 0


def cmd_decision(args) -> int:
    if getattr(args, "dry_run", False) and args.action not in DRY_RUN_ACTIONS:
        raise SystemExit(f"decision {args.action} 不支持 --dry-run（只有 {'、'.join(DRY_RUN_ACTIONS)} 支持）；"
                         "consumed-sweep 等用 --apply 控制，缺省只演练")
    dc = DecisionsClient(branch=args.branch)
    a = args.args
    if args.action == "exclusions":
        return _exclusions(args, a[0])
    if args.action == "land-gate-daily":       # land-gate-daily <UTC 日期> [book-text 克隆]：各入口当天记录几趟、书文仓当天几个改字提交
        from . import land_gate_daily as LG
        print(json.dumps(LG.daily(a[0], a[1] if len(a) > 1 else None), ensure_ascii=False, indent=1))
        return 0
    if args.action == "text-audit":
        return _text_audit(args, dc, a)
    if args.action == "list":
        if args.u is not None and not args.book:
            raise SystemExit("decision list --u 必须同时给 --book：u 每册各自编号，不带册会串册")
        n = 0
        for d in dc.iter_book(a[0], args.book, u=args.u, level=args.level, confirmed=False if args.unconfirmed else None):
            print(json.dumps(d, ensure_ascii=False))
            n += 1
            if n >= args.limit:
                break
    elif args.action == "count":
        c = Counter((d["level"], d["confirmed"]) for d in dc.iter_book(a[0], args.book))
        for (lv, ok), n in sorted(c.items()):
            print(f"{lv}\t{'已确定' if ok else '未确定'}\t{n}")
        print(f"合计\t{sum(c.values())}")
    elif args.action == "to-land":
        for d in dc.to_land(a[0], a[1]):
            print(json.dumps(d, ensure_ascii=False))
    elif args.action == "consumed":
        print(dc.mark_consumed(a[0], a[2:], a[1]))
    elif args.action == "ai-gap":
        from . import decision_ai_gap as G
        return G.main(list(a) + (["--vols", args.vols] if args.vols else []) + (["--out", args.out] if getattr(args, "out", None) else [])
                      + (["--fill-ids", args.fill_ids] if args.fill_ids else []) + (["--skip-vols", args.skip_vols] if args.skip_vols else [])
                      + (["--reviewed-list", args.reviewed_list] if args.reviewed_list else [])
                      + [x for d in args.revoked_dir for x in ("--revoked-dir", d)])
    elif args.action in ("consumed-sweep", "consumed-audit"):
        from . import decision_consume as DC
        vols = {x.strip() for x in (args.vols or "").split(",") if x.strip()} or None
        if args.action == "consumed-sweep" and args.legacy and args.apply and not (getattr(args, "ticket", None) or "").strip():
            print("✗ consumed-sweep --legacy --apply 必须带 --ticket <卡号或原因>（存量整批标 consumed／superseded 不可轻易再跑；12-13/14 殿本、全唐文、史記整批标过一次）。只演练去掉 --apply。", file=sys.stderr)
            return 2
        if args.ai and args.action == "consumed-sweep":      # AI 级：不看 consumed，按 seq 全量比；--apply 只标「现文本已是这个字」的现行 AI 行
            from . import decision_ai_gap as G
            sk = {x.strip() for x in (args.skip_vols or "").split(",") if x.strip()}
            res = G.sweep_ai(a[0], apply=args.apply, vols=vols, skip_vols=sk, revoked=G.load_revoked(*args.revoked_dir))
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 0
        res = (DC.sweep(a[0], apply=args.apply, vols=vols, legacy=args.legacy, orphans=("reset" if args.reset_orphans else ("report" if args.orphans else "")), **({"levels": ("human", "reader", "ai")} if args.ai else {})) if args.action == "consumed-sweep"
               else DC.audit(a[0], reset=args.reset, vols=vols))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 1 if args.action == "consumed-audit" and res["bad"] and not args.reset else 0
    elif args.action == "reanchor":           # 给已有人裁补锚（source_rev）另写一份，只补锚不改字；缺省演练
        from . import reanchor
        return reanchor.run(a[0], list(a[1:]), apply=args.apply)
    elif args.action == "from-artifact":      # 用户在 artifact 页点选后写人裁的标准入口（artifact_human.py 文件头有规矩）；缺省演练，--apply 才写
        from . import artifact_human
        n_none = _none_declared(args, a[1])      # 「都不是／看不清」必须交代：给表，或显式 --none-count 0
        rc = artifact_human.run(a[0], a[1], apply=args.apply, expect=(None if args.expect is None else args.expect - n_none))
        if args.none_tsv:
            from .ops.none_vote_gate import gate_tsv
            rc2 = gate_tsv(args.none_tsv, ws=a[0], label="from-artifact")
            rc = rc or rc2
        return rc
    elif args.action == "follow":             # 跟随格标记：只加 follow 标，字／级别／锚点不变；缺省干跑
        from . import follow_mark
        if not (args.book and args.u_file):
            raise SystemExit("decision follow <ws> --book 册 --u-file 清单 [--batch 批名] [--apply]")
        return follow_mark.run(dc, a[0], args.book, args.u_file, batch=args.batch, apply=args.apply)
    elif args.action == "from-events":
        from . import decisions_sync
        print(json.dumps(decisions_sync.divert_event_files(a[0], a[1:], branch=args.branch, client=dc, dry_run=args.dry_run), ensure_ascii=False))
    elif args.action in ("pull", "push"):
        from pathlib import Path
        from . import decisions_sync
        res = (decisions_sync.pull(Path("."), a[0], branch=args.branch, client=dc, full=args.full) if args.action == "pull"
               else decisions_sync.push_pending(Path("."), a[0], branch=args.branch, client=dc, dry_run=args.dry_run))
        print(json.dumps(res, ensure_ascii=False))
    else:
        d = dc.submit(a[0], a[1], u=args.u, kind=args.kind, value=args.value, cell_key=args.cell_key, by=args.by, caller_kind="model" if args.model else "script")
        print(json.dumps(d, ensure_ascii=False))
    return 0


def _exclusions(args, ws: str) -> int:
    """排除名单对账（``ops/exclusion_reconcile``）：名单取当前工作区（``-w`` 或 ``GUJI_WORKSPACE``）的 ``config/crop_exclusions.jsonl``。"""
    from ._cv import exclusions_path
    from .ops import exclusion_reconcile as XR
    ex = exclusions_path()
    res = XR.run(ws, ex, apply_=args.apply, add=args.add, by_key=args.by_key)
    pl = res.pop("plan")
    print(f"{ws} 排除名单 {res['rows']} 行（{ex}）：撤 {res['retire']}、待核（按格号）{res['review']}、保留 {res['keep']}、"
          f"无法比较 {res['skipped']}" + (f"、缺行 {res['missing']}" if args.add else ""))
    for k, tag in (("retire", "撤"), ("review", "待核")):
        for p in pl[k]:
            print(f"  {tag} {XR.brief(p)}")
    for p in pl["missing"]:
        w = p["winner"]
        print(f"  缺行 {w.get('book')} u{w.get('u')} {w.get('cell_key')} 最新人裁 {w.get('kind')}（{w.get('id')} {w.get('ts')}）")
    if args.apply:
        print(f"已改本机名单（撤到 crop_exclusions_retired.jsonl）：{res.get('retired', 0)} 行；之后 guji db push 推回中心库，名单一变各册 seed_admit 会按指纹过期")
    elif res["retire"]:
        print("（只是演练；加 --apply 才改）")
    return 0


COMMANDS = {"decision": (add_parser, cmd_decision)}
