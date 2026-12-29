# -*- coding: utf-8 -*-
"""`guji config lint`、`guji start new-book check`（WYG 12-20 复盘 P0-H，细则见 `config_lint.py` 模块头）。

    guji config lint [<册>…] [-w <工作区>] [--rules L1,L2,…] [--allow L1:02,L3:*|放行清单] [--out lint.json]
        逐册查配置静默无效／冗余：L1 页开关行未声明、L2 页型缺必要参数、L3 与下层同值的键、L4 cv_version 低于组要求
        （L3b 册层压组层不同值，仅信息）。每条规则每册都出一行：零命中／命中／没扫（写原因）／不适用。
        退出 0＝无错误；1＝有错误；2＝一册都没读到。

    guji start new-book check [<册>…] [-w <工作区>] [--group-min wenyuange@24] [--cv-min 0.11.28]
        开书／首跑检查清单：组配置版本、cv_version、参校本 page_pins、借库、page_switches 声明、config lint 干净。
        退出 0＝全过（skip 不算失败）；1＝有 fail；2＝没读到配置。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _ws(args) -> Path | None:
    if getattr(args, "workspace", None):
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).resolve())
    w = os.environ.get("GUJI_WORKSPACE")
    return Path(w) if w else None


def _cmd_lint(args) -> int:
    from . import config_lint as cl
    ws = _ws(args)
    rows, seen, bad = cl.run_lint(ws, args.vols or None)
    if args.allow:
        a = Path(args.allow)
        cl.apply_allow(rows, cl.parse_allow(a.read_text(encoding="utf-8") if a.is_file() else args.allow))
    if args.rules:
        want = {r.strip() for r in args.rules.split(",")}
        rows = [r for r in rows if r.rule in want]
    if not seen:
        print("config lint：一册配置都没读到。" + ("；".join(bad) if bad else ""), file=sys.stderr)
        return 2
    print(cl.render_lint(rows, seen, bad))
    if args.out:
        Path(args.out).write_text(json.dumps(
            {"vols": seen, "unreadable": bad,
             "rows": [dict(vol=r.vol, rule=r.rule, status=r.status, allowed=r.allowed, n=r.n, note=r.note, items=r.items) for r in rows]},
            ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if any(r.is_error for r in rows) else 0


def _cmd_newbook_check(args) -> int:
    from . import config_lint as cl
    ws = _ws(args)
    d = cl.data_dir(ws)
    if d is None or not (d / "books").is_dir():
        print("new-book check：没有工作区／数据目录（设 GUJI_WORKSPACE 或 -w，先 `guji db pull`）", file=sys.stderr)
        return 2
    books, corpus = d / "books", d / "corpus"
    vols = cl.list_vols(books, args.vols or None)
    sw = cl.switch_counts(corpus, None)
    borrow = None
    wsy = (ws or d) / "workspace.yaml"
    if wsy.is_file():
        try:
            import yaml
            borrow = ((yaml.safe_load(wsy.read_text(encoding="utf-8")) or {}).get("glyph_lib") or {}).get("borrow") or []
        except Exception:
            borrow = None
    fails = 0
    read = 0
    for v in vols:
        layers, err, n, fok, gc = cl.load_vol(books, v, sw, corpus)
        if layers is None:
            print(f"册 {v}\n  － 配置读不到，没查：{err[:160]}")
            continue
        read += 1
        rows = cl.lint_vol(v, layers, switch_rows=n, switch_file_ok=fok, group_cv=gc)
        eff = cl.merged(layers)
        pp = cl._get(eff, ("params", "align_ref", "page_pins"))
        pins_ok = (corpus / str(pp)).is_file() if pp and corpus.is_dir() else None
        checks = cl.new_book_checks(layers, group_min=args.group_min, cv_min=args.cv_min, pins_file_exists=pins_ok,
                                    ws_borrow=borrow, lint_errors=sum(1 for r in rows if r.is_error))
        print(cl.render_checks(v, checks))
        fails += sum(1 for c in checks if c.status == "fail")
    if not read:
        return 2
    print(f"\n共 {read} 册，未通过项 {fails} 个" + ("（首跑前补齐）" if fails else "，清单全过"))
    return 1 if fails else 0


def add_config_parser(sub) -> None:
    p = sub.add_parser("config", help="配置体检：lint（页开关未声明／页型缺参数／与下层同值／cv 低于组要求）")
    ss = p.add_subparsers(dest="config_cmd", required=True)
    lp = ss.add_parser("lint", help="逐册查配置静默无效／冗余；零命中与没扫分开写")
    lp.add_argument("vols", nargs="*", help="册号（缺省全部）")
    lp.add_argument("-w", "--workspace", default=None)
    lp.add_argument("--rules", default="", help="只看这些规则，如 L1,L4（缺省全部）")
    lp.add_argument("--allow", default="", help="人看过、明确放行的命中：`L1:02,L1:04-05,L3:*` 或放行清单文件（每项 规则:册；册写 * 为全册）；仍列出，不计错误")
    lp.add_argument("--out", default="", help="另存 JSON")
    np_ = ss.add_parser("norm-check", help="归一键四处一致性（工作区 codepoints.yaml／book_defaults／册 yaml 对 book-text scripts/codepoints.json；GUJI-906）；有新增不一致或登记过期退出 1")
    np_.add_argument("-w", "--workspace", default=None, help="中心库工作区 id（缺省全部）")
    np_.add_argument("--booktext", default="", help="本地 scripts/codepoints.json（缺省读 GitHub dev 分支 raw）")


def add_newbook_parser(sub) -> None:
    p = sub.add_parser("new-book", help="开书／首跑检查清单：check（组版本、cv、page_pins、借库、page_switches、config lint）")
    ss = p.add_subparsers(dest="newbook_cmd", required=True)
    cp = ss.add_parser("check", help="首跑前核对；有未通过项退出 1")
    cp.add_argument("vols", nargs="*", help="册号（缺省全部）")
    cp.add_argument("-w", "--workspace", default=None)
    cp.add_argument("--group-min", default="wenyuange@24", help="要求的组配置及最低版本（缺省 wenyuange@24）")
    cp.add_argument("--cv-min", default="0.11.28", help="要求的最低 cv 版本（缺省 0.11.28）")


def _cmd_config(args) -> None:
    if getattr(args, "config_cmd", "") == "norm-check":
        from .ops import norm_consistency
        sys.exit(norm_consistency.run(args))
    sys.exit(_cmd_lint(args))


def _cmd_newbook(args) -> None:
    sys.exit(_cmd_newbook_check(args))


COMMANDS = {
    "config": (add_config_parser, _cmd_config),
    "new-book": (add_newbook_parser, _cmd_newbook),
}
