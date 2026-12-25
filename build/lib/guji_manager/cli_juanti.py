"""guji juanti-check <book-text 版本目录>：卷号连续性检查（QTW 12-24；GM2 通用版，只告警）。逻辑见 ``juanti_check``。"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _cmd(a) -> None:
    from . import juanti_check as J
    miss = {int(x) for x in str(a.missing or "").replace("，", ",").split(",") if x.strip().isdigit()}
    r = J.check_dir(Path(a.vdir), missing=miss, min_titles=a.min_titles)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    elif r["skipped"]:
        print(f"没有卷题行（只有 {r['n_titles']} 个），跳过")
    else:
        hard = [f for f in r["findings"] if f.get("level") == "hard"]
        soft = [f for f in r["findings"] if f.get("level") != "hard"]
        print(f"卷题 {r['n_titles']} 个（前缀「{r['prefix']}」）：硬错 {len(hard)}、提示 {len(soft)}")
        for f in hard + (soft if a.all else []):
            print(f"  [{f.get('level')}] {f['vol']}册 第{f['page']}页「{f['text']}」：{f['why']}")
        if soft and not a.all:
            print("  （提示级往前跳的没列，--all 看全部）")
    if a.strict and any(f.get("level") == "hard" for f in r["findings"]):
        sys.exit(1)


def add_parser(sub) -> None:
    p = sub.add_parser("juanti-check", help="卷号连续性检查：每册卷题行解析成数，相邻须相等或差 1，读不成数也报（只告警；--strict 硬错退出 1）")
    p.add_argument("vdir", help="book-text 里一个版本目录（含 NNN.char.json），如 Book/v/k/0/995ejelvk0/default")
    p.add_argument("--missing", default="", help="确实缺的卷号，逗号分隔（缺卷放过）")
    p.add_argument("--min-titles", type=int, default=3, help="卷题行少于这个数的书整体跳过")
    p.add_argument("--all", action="store_true", help="连提示级（往前跳）也列")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--json", action="store_true")


COMMANDS = {"juanti-check": (add_parser, _cmd)}
