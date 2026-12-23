# -*- coding: utf-8 -*-
"""guji env-check：只列环境变量「有/无」，不输出值、长度和前缀（GUJI-846，GM2 12-23）。

用法：guji env-check                 # GUJI_*、SECRETS_*、*TOKEN* 等已设的变量名＋常备令牌（没设的报「无」）
      guji env-check GUJI_DATA_TOKEN_READ JOBSDB_TOKEN_RO   # 只问这几个
退出码：点名查询时有一个「无」就是 1，方便脚本判断；不点名恒为 0。
看环境变量一律用它，不要 echo／env／printenv／set -x（令牌会进会话输出）。
"""
from __future__ import annotations

import sys

from .secret_mask import env_presence


def add_parser(sub):
    p = sub.add_parser("env-check", help="只列环境变量有/无（不输出值、长度、前缀）")
    p.add_argument("names", nargs="*", help="只查这些变量名；缺省列常备令牌和 GUJI_*／SECRETS_* 等已设变量")
    return p


def run(names: list[str], environ=None, out=None) -> int:
    out = out or sys.stdout
    rows = env_presence(patterns=(), expected=tuple(names), environ=environ) if names else env_presence(environ=environ)
    for n, ok in rows:
        print(f"{n}\t{'有' if ok else '无'}", file=out)
    return 1 if names and any(not ok for _, ok in rows) else 0


def _cmd(args):
    sys.exit(run(args.names))


COMMANDS = {"env-check": (add_parser, _cmd)}
