"""``guji recompute …``：自动重算（见本包 ``__init__``）。

    guji recompute status <工作区> <册> [--json]       # idle／busy＋起始时间／excluded＋原因（给 GM4 collect-all）
    guji recompute exclude add <工作区> <书id> <册…> --reason … [--expires 2026-12-20T00:00:00Z]
    guji recompute exclude rm <工作区> <册…> [--resume-rev N]
    guji recompute exclude list [<工作区>]
    guji recompute plan [--books …]                      # A 级：只出单（W1／W2 做完前报未实现）
    guji recompute level                                 # 看当前开关（GUJI_RECOMPUTE_LEVEL，缺省 off）
    guji recompute cursor-init <工作区> [--rev N]        # 首次启用：游标设到当前中心库 rev，不回捡历史

读不到中心库：``status`` 退出码 2 并打印 ``{"status": "unknown"}``，调用方按「不排除」退化（GM4 定）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import level


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="guji recompute", description="钉子与裁定落库后自动重算")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="册的重算状态：idle／busy／excluded")
    s.add_argument("ws", help="中心库工作区名")
    s.add_argument("vol")
    s.add_argument("--json", action="store_true")
    e = sub.add_parser("exclude", help="册级排除名单")
    es = e.add_subparsers(dest="ex_cmd", required=True)
    a = es.add_parser("add")
    a.add_argument("ws")
    a.add_argument("book", help="书 id")
    a.add_argument("vols", nargs="+")
    a.add_argument("--reason", required=True)
    a.add_argument("--expires", default=None, help="到期时刻（UTC ISO）；不写＝直到撤销")
    r = es.add_parser("rm")
    r.add_argument("ws")
    r.add_argument("vols", nargs="+")
    r.add_argument("--resume-rev", type=int, default=None, help="撤销时的中心库 rev（之后从它起算）")
    li = es.add_parser("list")
    li.add_argument("ws", nargs="?")
    pl = sub.add_parser("plan", help="A 级：只出单，不交")
    pl.add_argument("--books", nargs="*")
    sub.add_parser("level", help="看当前开关级别")
    ci = sub.add_parser("cursor-init", help="首次启用：把工作区游标设到当前中心库 rev（之后的事件才算，不回捡历史）")
    ci.add_argument("ws")
    ci.add_argument("--rev", type=int, default=None, help="不给就取中心库现行 max(changes.rev)")
    return p


def _current_rev() -> int:
    from ..datastore import d1conn
    cur = d1conn.connect().cursor()
    from ..datastore.changes_tables import REV_HEAD_EXPR
    cur.execute(f"SELECT {REV_HEAD_EXPR}")
    return int(cur.fetchall()[0][0])


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    from . import ledger as L
    if a.cmd == "level":
        print(level())
        return 0
    if a.cmd == "status":
        try:
            st = L.status(a.ws, a.vol)
        except Exception as e:  # noqa: BLE001 —— 读不到账：调用方按「不排除」退化
            print(json.dumps({"status": "unknown", "error": f"{type(e).__name__}: {str(e)[:200]}"}, ensure_ascii=False))
            return 2
        if a.json:
            print(json.dumps(st, ensure_ascii=False))
        else:
            extra = {"busy": lambda: f"（{st['state']}，自 {st['since']}）",
                     "excluded": lambda: f"（{st['reason']}）"}.get(st["status"], lambda: "")()
            print(f"{a.ws}/{a.vol}：{st['status']}{extra}")
        return 0
    if a.cmd == "exclude":
        by = os.environ.get("GUJI_ACTOR") or "?"
        if a.ex_cmd == "add":
            for v in a.vols:
                L.exclude_add(a.ws, a.book, v, a.reason, by=by, expires_at=a.expires)
            print(f"已排除 {a.ws} {len(a.vols)} 册：{a.reason}")
        elif a.ex_cmd == "rm":
            n = sum(L.exclude_rm(a.ws, v, by=by, resume_rev=a.resume_rev) for v in a.vols)
            print(f"撤销 {n} 条排除")
        else:
            for r in L.exclude_list(a.ws):
                print(f"{r['ws']}\t{r['vol']}\t{r['reason']}\t{r['by']}\t{r.get('expires_at') or ''}\t{r['created_at']}")
        return 0
    if a.cmd == "cursor-init":
        rev = a.rev if a.rev is not None else _current_rev()
        if L.cursor_get(a.ws) is not None:
            print(f"✗ {a.ws} 已有游标 {L.cursor_get(a.ws)}；游标只进不退，不重设", file=sys.stderr)
            return 1
        L.cursor_set(a.ws, rev)
        print(f"{a.ws} 游标设为 {rev}")
        return 0
    if a.cmd == "plan":
        from . import loop
        try:
            print(json.dumps(loop.once(books=a.books, dry=True), ensure_ascii=False, indent=1, default=str))
        except NotImplementedError as e:
            print(f"✗ 还没做完：{e}", file=sys.stderr)
            return 3
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
