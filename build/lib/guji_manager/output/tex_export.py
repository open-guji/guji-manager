"""`guji output export tex`：book-text 的 char 排成 luatex-cn 的 `.tex`（第五步 5a 导出，GM5）。

生成器在 open-guji/book-text-util 的 `python/`（`python -m book_text_util luatex gen|check`），这里只是命令入口：
- 缺省 `gen`：出 `.tex`，`--mode full`（语义版，逐列对齐原书）或 `digital`（逐格版）；
- `--check`：另外编译（要 TeX Live 与字体）并核对「逐列对齐原书 m/n 列」；
- 其余参数（`--chapter`、`--mode`、`--pages`、`-o` 等）原样交给生成器，`python -m guji_manager.output.tex_export -h` 看这里的参数，
  生成器的全部参数见 `python -m book_text_util luatex gen -h`。

生成器源码位置：`--util-src`，或环境变量 `GUJI_BOOK_TEXT_UTIL_SRC`，缺省找与本仓同级的 `book-text-util/python/src`。
只读 book-text 的版本目录，不改它。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ENV_UTIL_SRC = "GUJI_BOOK_TEXT_UTIL_SRC"


def find_util_src(explicit: str | None = None) -> Path | None:
    """book-text-util 的 `python/src`：显式参数 > 环境变量 > 与本仓同级的 book-text-util 克隆。"""
    cands = [explicit, os.environ.get(ENV_UTIL_SRC)]
    here = Path(__file__).resolve().parents[2]
    cands += [str(here.parent / "book-text-util" / "python" / "src"),
              str(here.parent / "open-guji" / "book-text-util" / "python" / "src")]
    for c in cands:
        if c and (Path(c) / "book_text_util").is_dir():
            return Path(c)
    return None


def build_cmd(version_dir: str, *, check: bool, rest: list[str], out: str | None, pages: str | None) -> list[str]:
    """交给生成器的命令行（不含解释器路径之外的环境）。"""
    argv = [sys.executable, "-m", "book_text_util", "luatex", "check" if check else "gen", version_dir]
    if pages and pages != "all":
        argv += ["--pages", pages]
    if out:
        argv += ["--work" if check else "-o", out]
    return argv + list(rest)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="guji output export tex", description=__doc__.split("\n")[0])
    ap.add_argument("version_dir", help="book-text 的版本目录（含 index.json），如 Book/g/z/k/96mid1ogzk/default")
    ap.add_argument("--check", action="store_true", help="编译并核对逐列对齐原书（要 TeX Live 与字体）")
    ap.add_argument("--out", default=None, help="gen：输出 .tex 文件路径（生成器的 -o，必给）；check：编译工作目录（--work）")
    ap.add_argument("--pages", default="all", help="只出这些扫描页，如 1-36")
    ap.add_argument("--util-src", default=None, help="book-text-util 的 python/src，缺省按环境变量或同级目录找")
    a, rest = ap.parse_known_args(argv)               # 不认识的（--chapter、--mode 等）原样交给生成器
    src = find_util_src(a.util_src)
    if src is None:
        print(f"✗ 找不到 book-text-util：用 --util-src 指向它的 python/src，或设环境变量 {ENV_UTIL_SRC}", file=sys.stderr)
        return 2
    if not (Path(a.version_dir) / "index.json").exists():
        print(f"✗ {a.version_dir} 不是 book-text 版本目录（缺 index.json）", file=sys.stderr)
        return 2
    cmd = build_cmd(a.version_dir, check=a.check, rest=rest, out=a.out, pages=a.pages)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(src), os.environ.get("PYTHONPATH")])))
    print("→ " + " ".join(cmd), file=sys.stderr)
    return subprocess.call(cmd, env=env)


if __name__ == "__main__":
    sys.exit(main())
