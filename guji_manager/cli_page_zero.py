"""guji page-zero-check：整页清零检查（GM2 12-24，CV0 令；逻辑见 ``page_zero``）。

* ``--root <book-text 克隆> --base <提交> [--head <提交>]``：每个改动的 ``NNN.char.json``，旧版有真字、新版整页没有的页 → 报错退出 1。
* ``--pack <包目录>``：另查「包里这页有真字、书文这页没有」（只看改动册；包目录里放同名 NNN.char.json）。
* 册配置 ``text_skip_pages`` 登记的页放过（按 ``--book <册名>`` 读；不给读不到就当没有）。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _git(root: str, *a: str) -> str:
    return subprocess.run(["git", "-C", root, *a], check=True, capture_output=True, text=True).stdout


def _cmd(a) -> None:
    from . import page_zero as Z
    head = a.head or "HEAD"
    files = [f for f in _git(a.root, "diff", "--name-only", a.base, head).splitlines() if f.endswith(".char.json")]
    skip: set[int] = set()
    if a.book:
        from .text_skip import skip_pages
        skip = set(skip_pages(a.book))
    bad = 0
    for f in files:
        try:
            old = json.loads(_git(a.root, "show", f"{a.base}:{f}"))
        except subprocess.CalledProcessError:
            old = None                       # 新增文件
        try:
            new = json.loads(_git(a.root, "show", f"{head}:{f}"))
        except subprocess.CalledProcessError:
            continue                          # 删文件另论
        z = Z.zeroed_pages(old, new, skip)
        if z:
            bad += 1
            print(f"✗ {f}：{Z.message(a.book or '', z, '旧版有真字、新版整页没有真字的页')}")
        if a.pack:
            pk = Path(a.pack) / Path(f).name
            if pk.exists():
                m = Z.pack_missing_pages(json.loads(pk.read_text(encoding="utf-8")), new, skip)
                if m:
                    bad += 1
                    print(f"✗ {f}：{Z.message(a.book or '', m, '包里有真字、书文整页没有的页')}")
    print(f"查了 {len(files)} 个 char.json，问题 {bad} 个")
    if bad and not Z.waived():
        sys.exit(1)


def add_parser(sub) -> None:
    p = sub.add_parser("page-zero-check", help="整页清零检查：两个提交之间有页真字归零、或包里有字书文整页空 → 退出 1（text_skip_pages 登记的页放过）")
    p.add_argument("--root", required=True, help="book-text 克隆目录")
    p.add_argument("--base", required=True)
    p.add_argument("--head", default="")
    p.add_argument("--book", default="", help="册名（读 text_skip_pages 放过的页）")
    p.add_argument("--pack", default="", help="包目录（同名 NNN.char.json），给了才查「包里有字、书文没有」")


COMMANDS = {"page-zero-check": (add_parser, _cmd)}
