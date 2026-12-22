#!/usr/bin/env python3
"""左行单行小注（cv 方案 A，列旗 jiazhu_left_solo）收尾：撤下退役假 a 上还开着的待审条目。

时点（CV2/GM4 12-22 定）：**换包落账（`guji uid advance` 真退役）之后、发站之前**。顺序：
  1. 换包 → uid advance 真退役（lineage 记 {u, gone:true, why:"jiazhu_left_solo"}）
  2. 本脚本（默认只列；--apply 才撤）：对账里 why=jiazhu_left_solo 的退役 u，逐个 ``guji pending withdraw <册> u<号> --why …``
  3. guji db sync（--sync 顺带）→ 发站
漏了这步，退役 u 的待审卡会留在网站上指向已不存在的格（孤儿票，后汉书 06 u12614 / pi_824e065e799d）。

用法：  withdraw_left_solo_pending.py <书册名，如 vol06 或 06> -w <工作区> [--apply] [--sync]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

WHY = "左行单行小注假 a 退役（jiazhu_left_solo），格已不存在"


def retired_left_solo_us(book: str) -> list[int]:
    from guji_manager.cell_ref import _ledger
    from guji_manager.swap.booktext import LEFT_SOLO_WHY
    led = _ledger(book)
    if led is None or not led.exists:
        raise SystemExit(f"✗ {book} 没有字格身份账（先 guji uid advance）")
    return sorted(u for u, w in led.retired_why().items() if w == LEFT_SOLO_WHY)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("book", help="册号（身份账与 guji pending 用的册名）")
    ap.add_argument("-w", "--workspace", required=True)
    ap.add_argument("--apply", action="store_true", help="真撤（缺省 --dry-run 只列）")
    ap.add_argument("--sync", action="store_true", help="撤完 guji db sync 并触发网站 proofing-sync")
    a = ap.parse_args(argv)
    us = retired_left_solo_us(a.book)
    print(f"{a.book}：账里 why=jiazhu_left_solo 的退役 u {len(us)} 个")
    if not us:
        return 0
    cmd = ["guji", "pending", "withdraw", a.book, *[f"u{u}" for u in us], "--why", WHY, "-w", a.workspace]
    if not a.apply:
        cmd.append("--dry-run")
    elif a.sync:
        cmd.append("--sync")
    env = dict(os.environ, GUJI_ACTOR=os.environ.get("GUJI_ACTOR") or "GM4")
    print("$", " ".join(cmd))
    return subprocess.run(cmd, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
