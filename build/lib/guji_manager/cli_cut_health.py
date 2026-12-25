# -*- coding: utf-8 -*-
"""guji cut-health：只读产物包的切字体检；guji cut-health --flip：新旧两包逐格翻转（CV2，12-22）。

  guji cut-health <产物根>/<册> [<册>…] [--book-id ID] [--declared 12,40] [--jsonl 出] [--tsv 出]
  guji cut-health --flip <旧包册目录> <新包册目录> [--iou 0.85] [--pages 168,182] [--tsv 出]
`<产物根>/<册>` 里要有 row_segment/（可有 border_detect_gate/）。取包：`guji products pack fetch <册> -w <书仓> --to <产物根> --steps row_segment,border_detect_gate`。
退出码：0 全 OK；1 有 WARN；2 有 BLOCK／flip 有新坏（NEW_NOCOLS／NEW_ERR／丢字格）；3 没有产物。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _cmd(args) -> int:
    rc = _run(args)
    if rc:
        raise SystemExit(rc)     # 总入口不一定回传返回值，退出码用 SystemExit 保证
    return rc


def _run(args) -> int:
    from .ops import cut_health as CH
    if args.flip:
        if len(args.dirs) != 2:
            print("--flip 要两个目录：旧包册目录 新包册目录", file=sys.stderr)
            return 64
        pages = {int(x) for x in args.pages.split(",")} if args.pages else None
        r = CH.flip_vol(Path(args.dirs[0]), Path(args.dirs[1]), iou=args.iou, pages=pages)
        for x in r["rows"][:200]:
            print(f"p{x['page']}\tc{x['col']}\t{';'.join(x['tags'])}\t{x['n_old']}->{x['n_new']}\tworst={x['worst_iou']}")
        print(json.dumps(r["summary"], ensure_ascii=False))
        if args.tsv:
            Path(args.tsv).write_text("page\tcol\ttags\tn_old\tn_new\tworst_iou\n" + "\n".join(
                f"{x['page']}\t{x['col']}\t{';'.join(x['tags'])}\t{x['n_old']}\t{x['n_new']}\t{x['worst_iou']}" for x in r["rows"]),
                encoding="utf-8")
        s = r["summary"]
        if args.jsonl:
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            ls = CH.flip_metric_lines(args.book_id or Path(args.dirs[1]).parent.name, Path(args.dirs[1]).name, s, ts,
                                      args.old_tag or Path(args.dirs[0]).parent.name, args.new_tag or Path(args.dirs[1]).parent.name)
            Path(args.jsonl).write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in ls) + "\n", encoding="utf-8")
        return 2 if (s["new_nocols_pages"] or s["new_err_cols"] or s["char_lost"]) else (1 if s["flip_cols"] else 0)
    declared = {int(x) for x in args.declared.split(",")} if args.declared else set()
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    worst, lines, tsv = 0, [], ["册\t页\t列\t格\tr\t档\t列内字格"]
    for d in args.dirs:
        vd = Path(d)
        sc = CH.scan_vol(vd, declared)
        if not sc["metrics"]["N_PAGES"]:
            print(f"✗ {vd}：没有 row_segment 产物（目录不对或没取包）", file=sys.stderr)
            return 3
        tsv += [f"{vd.name}\t{x['page']}\t{x['col']}\t{x['slot']}\t{x['r']}\t{x['tier']}\t{x['n_cells']}"
               for x in sorted(sc["detail"]["merge_suspects"], key=lambda x: -x["r"])]
        ev = CH.evaluate(sc["metrics"])
        bad = {k: v for k, v in ev.items() if v in ("WARN", "BLOCK", "MISSING")}
        print(f"{vd}: {sc['metrics']['N_PAGES']} 页 {sc['metrics']['N_COLS']} 列  " +
              ("  ".join(f"{k}={sc['metrics'][k]!r}[{v}]" for k, v in bad.items()) or "OK"))
        if any(v == "BLOCK" for v in ev.values()):
            worst = max(worst, 2)
        elif bad:
            worst = max(worst, 1)
        lines += CH.metric_lines(args.book_id or vd.parent.name, vd.name, sc, ts, window=args.window or "vol")
    if args.tsv:        # 扫描模式的 --tsv：并格嫌疑格清单（逐格看图用）
        Path(args.tsv).write_text("\n".join(tsv) + "\n", encoding="utf-8")
    if args.jsonl:
        Path(args.jsonl).write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    return worst


def add_parser(sub) -> None:
    p = sub.add_parser("cut-health", help="[v2] 只读产物包的切字体检（页周期贴下界、DP 无解、无列页、中间空洞列…）；--flip 新旧包逐格翻转")
    p.add_argument("dirs", nargs="+", help="包里的册目录（含 row_segment/）；--flip 时为 旧 新 两个")
    p.add_argument("--flip", action="store_true")
    p.add_argument("--iou", type=float, default=0.85)
    p.add_argument("--pages", help="--flip：只比这些页，逗号分隔")
    p.add_argument("--book-id", help="metrics tag 里的 book_id（缺省取册目录的上一级名）")
    p.add_argument("--declared", help="册配置 page_kinds 声明过的页，逗号分隔（不进 P 低／无列页统计）")
    p.add_argument("--jsonl", help="写 GM3 §5.2 格式 metrics jsonl")
    p.add_argument("--tsv", help="--flip：写翻转明细；扫描模式写并格嫌疑格清单")
    p.add_argument("--window", help="--jsonl：window 字段，契约写法 pack:<包标签>（缺省 vol）")
    p.add_argument("--old-tag", help="--flip --jsonl：旧版本标签（window 用），缺省取旧包上级目录名")
    p.add_argument("--new-tag", help="--flip --jsonl：新版本标签")


COMMANDS = {"cut-health": (add_parser, _cmd)}
