#!/usr/bin/env python3
"""把 changelog.d/*.md 片段并进 CHANGELOG.md 的 `## [未发版]` 一节（GM2 12-06，Book 同意）。

用法：python3 scripts/changelog_collect.py [--write] [--root 仓根]
缺省只预览；--write 才改 CHANGELOG.md 并删掉已并入的片段（README.md 不动）。
片段按文件名排序，每个片段 strip 后原样作为若干行追加在该节现有行之后。没有「未发版」一节报错退出（退出码 1）。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HEAD = "## [未发版]"


def fragments(root: Path) -> list[Path]:
    d = root / "changelog.d"
    return sorted(p for p in d.glob("*.md") if p.name.lower() != "readme.md") if d.is_dir() else []


def merge(text: str, frags: list[str]) -> str:
    """把 frags 追加进 `## [未发版]` 一节末尾（下一个 `## ` 之前）。"""
    lines = text.split("\n")
    try:
        i = next(k for k, ln in enumerate(lines) if ln.strip() == HEAD)
    except StopIteration:
        raise SystemExit(f"CHANGELOG.md 没有「{HEAD}」一节")
    j = next((k for k in range(i + 1, len(lines)) if re.match(r"## ", lines[k])), len(lines))
    end = j
    while end > i + 1 and not lines[end - 1].strip():   # 节尾空行留在后面
        end -= 1
    add = [ln for f in frags for ln in f.strip().split("\n") if ln.strip()]
    return "\n".join(lines[:end] + add + lines[end:])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    a = ap.parse_args(argv)
    fs = fragments(a.root)
    if not fs:
        print("changelog.d 里没有片段")
        return 0
    texts = [p.read_text(encoding="utf-8") for p in fs]
    cl = a.root / "CHANGELOG.md"
    new = merge(cl.read_text(encoding="utf-8"), texts)
    print(f"{len(fs)} 个片段：" + "、".join(p.name for p in fs))
    if not a.write:
        print("（预览，未改文件；加 --write 并入）")
        return 0
    cl.write_text(new, encoding="utf-8")
    for p in fs:
        p.unlink()
    print("已并入 CHANGELOG.md 的 `## [未发版]`，片段已删")
    return 0


if __name__ == "__main__":
    sys.exit(main())
