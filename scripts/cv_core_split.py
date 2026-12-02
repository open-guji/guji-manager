#!/usr/bin/env python3
"""重算 tests/cv_independent.txt：manager 测试里哪些文件与 cv 无关，cv 仓 PR 上跑 `pytest tests --cv-core` 时跳过。

判法（2026-12-01 用户要 cv PR 只跑核心、迭代快）：一个测试文件算「核心」，只要
  1. 跑全套时它有任一条测试（含 setup/teardown）执行到 open_guji_cv 的代码（coverage 按条记上下文），或
  2. 文件里直接写到 open_guji_cv / `_cv` 门面（只查名字在不在的门面检查不执行 cv 代码，靠这条兜住）。
其余写进 cv_independent.txt。串行跑（-n 0）：cv 模块导入时执行的行记在先导入它的那条测试上，并行时归属随分组变、名单会抖。新加的测试文件不在名单里，缺省算核心——宁可多跑不漏跑。

用法（manager 根目录，_cv 已链到 cv 检出、两边都已 pip install -e）：
    pip install pytest-cov
    python scripts/cv_core_split.py            # 串行跑全套（约 5 分钟）并重写名单
    python scripts/cv_core_split.py --check    # 只比对，名单要变就退出 1
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "tests" / "cv_independent.txt"
HEADER = """\
# cv 仓 PR 跑 `pytest tests --cv-core` 时跳过的测试文件（与 cv 代码无关：不执行到 open_guji_cv、也不直接引用 _cv 门面）。
# 由 scripts/cv_core_split.py 生成，别手改；新测试文件不在这里，缺省算核心。manager 自己的 CI 照旧跑全套。
"""
_STATIC = re.compile(r"open_guji_cv|import _cv\b|guji_manager\._cv|\b_cv\.")


def _all_test_files() -> list[str]:
    return sorted(str(p.relative_to(ROOT)) for p in (ROOT / "tests").rglob("test_*.py"))


def _touching_files(cov_file: Path) -> set[str]:
    import coverage

    cov = coverage.Coverage(data_file=str(cov_file))
    cov.load()
    data = cov.get_data()
    out: set[str] = set()
    for f in data.measured_files():
        for ctxs in (data.contexts_by_lineno(f) or {}).values():
            for c in ctxs:
                if c:
                    out.add(c.split("::", 1)[0])
    return out


def compute() -> list[str]:
    with tempfile.TemporaryDirectory() as td:
        cov_file = Path(td) / ".coverage"
        env = dict(os.environ, COVERAGE_FILE=str(cov_file), GUJI_FETCH_MIN_FREE_GB="1")
        cmd = [sys.executable, "-m", "pytest", "tests", "-q", "-s", "-p", "no:cacheprovider", "-n", "0",
               "--cov=open_guji_cv", "--cov-context=test", "--cov-report="]
        r = subprocess.run(cmd, cwd=ROOT, env=env)
        if r.returncode != 0:
            sys.exit(f"全套没过（退出 {r.returncode}），先修红再重算名单")
        touching = _touching_files(cov_file)
    indep = []
    for rel in _all_test_files():
        if rel in touching:
            continue
        if _STATIC.search((ROOT / rel).read_text(encoding="utf-8")):
            continue
        indep.append(rel)
    return indep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    body = HEADER + "".join(f"{p}\n" for p in compute())
    if a.check:
        old = LIST.read_text(encoding="utf-8") if LIST.exists() else ""
        if old != body:
            print("cv_independent.txt 要更新：python scripts/cv_core_split.py")
            return 1
        print("名单没变")
        return 0
    LIST.write_text(body, encoding="utf-8")
    print(f"写 {LIST.relative_to(ROOT)}：{body.count(chr(10)) - HEADER.count(chr(10))} 个文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
