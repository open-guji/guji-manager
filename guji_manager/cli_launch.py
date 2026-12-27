"""`guji launch prepare <册> --label <main 包> -w <工作区> …`：新书首发的 prepare 段（无外部写，可交任务库 command 单并行）。

= 原 tools/开书/出v01.py：判停 → 交接单 → 第五步产物 → 导出 → book-text 本地加章 → local_check。
其余参数原样交给 v01.main（--book-text --title --juan --gate-only --force --promote --chapter --no-fetch）。
设计：ai-team domain/GM/GM4/新书首发一条命令-设计-2026-11-28.md。ship 段（推 book-text、land、web 登记）后续加。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("launch", help="新书首发：prepare 段（uid sync 之外的出 v0.1、book-text 本地加章）")
    p.add_argument("action", choices=["prepare"])
    p.add_argument("book", help="册名")
    p.add_argument("rest", nargs=argparse.REMAINDER, help="其余参数交 出v0.1（-w、--label、--book-text、--title …）")


def _arg(rest: list[str], *names: str) -> str | None:
    for i, x in enumerate(rest):
        if x in names and i + 1 < len(rest):
            return rest[i + 1]
        for n in names:
            if x.startswith(n + "="):
                return x.split("=", 1)[1]
    return None


def archive_stale_landed(landed: Path, ws, book: str, rest: list[str]) -> str | None:
    """landed.json 在时的判断（GM2 12-27，汉书 20 册：12-21 老包 land 待审单留下的记录挡住了首发）。
    只有同时满足才放行：① 书文仓里确实还没有这一章（读不到＝不放）；② 记录里的包标签 ≠ 这次要出的 main 包标签（--label）。
    放行＝把旧记录改名归档（landed.json.<包>.<时间>，不删），照首发往下走；其余一律返回拒绝原因（None＝已放行）。
    旧记录只有 digest／pack／at，没有待审单或人裁——那些在中心库，按格键、u 跟着格走，首发出 char 时由导出器读库带上，这里不挪。"""
    import json
    import time
    bt, label = _arg(rest, "--book-text"), _arg(rest, "--label")
    if not bt or not label:
        return "没给 --book-text／--label，核不了书文里有没有这一章"
    try:
        rec = json.loads(landed.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "旧记录读不了"
    if str(rec.get("pack") or "") == label:
        return f"记录里的包就是这次的 main 包 {label}"
    import yaml
    from .launch.v01 import chapter_for, published_state
    try:
        text_id = str(yaml.safe_load((Path(ws) / "workspace.yaml").read_text(encoding="utf-8")).get("id") or "")
    except OSError:
        return "读不到 workspace.yaml"
    st, _ = published_state(bt, text_id, chapter_for(book, Path(ws), _arg(rest, "--chapter")))
    if st != "new":
        return "书文里已有这一章" if st == "published" else "读不到书文仓（宁拦不放）"
    dst = landed.with_name(f"landed.json.{str(rec.get('pack') or 'nopack')}.{time.strftime('%Y%m%dT%H%M%S')}")
    landed.rename(dst)
    print(f"⚠ {book}：书文里还没有这一章、旧 landed.json 记的包 {rec.get('pack')} ≠ 现行 main 包 {label}，旧记录已归档为 {dst.name}，按首发往下走")
    return None


def cmd_launch(a) -> int:
    from .launch import v01
    rest = list(a.rest)
    ws = None
    for i, x in enumerate(rest):
        if x in ("-w", "--workspace") and i + 1 < len(rest):
            ws = rest[i + 1]
    ws = ws or os.environ.get("GUJI_WORKSPACE")
    if not ws:
        sys.exit("✗ 要 -w <工作区> 或 GUJI_WORKSPACE")
    if "-w" not in rest and "--workspace" not in rest:
        rest += ["-w", ws]
    landed = Path(ws) / "reports" / a.book / "_land" / "landed.json"
    if landed.exists():
        why = archive_stale_landed(landed, ws, a.book, rest)
        if why is not None:
            sys.exit(f"✗ {a.book} 已上过站（{landed}）：{why}；不是首发，换包走 guji land")
    os.environ.setdefault("GUJI_PRODUCTS_DIR", str(Path(ws) / "_launch_products"))
    return v01.main(["--book", a.book, *rest])


COMMANDS = {"launch": (add_parser, cmd_launch)}
