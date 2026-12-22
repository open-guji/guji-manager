# -*- coding: utf-8 -*-
"""定期基准自查（GM2，12-20 SCADA 要：跨书 bench_runs 断档）。

每书取几项轻量 bench（cut-gate、cut-2d，有金标的加 decide-guards），看中心库里最新一条 bench_runs 的 cv 版本：
落后当前最新正式 cv 一个 MINOR 以上（或根本没有）就交一张 bench 单（--publish，不标 --baseline；标基线仍走发版 promote）。
同一 bench+书已有排队／在跑的单不重交。跟 GM2 约每小时自查的节奏一起跑，不必一次全补：每次最多交 --max 张。

    python3 scripts/periodic_bench.py            # 只列要补哪些
    python3 scripts/periodic_bench.py --submit   # 交单
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

#: 书 id → (说明, 代表册, 额外 bench)。代表册取金标里页数少的一两册：不给 --vol 会整书金标册全跑，一单 >15 分钟，执行会话
#: 租约过期反复失联（12-20 三國志 #29465 失联 13 次）
BOOKS = {
    "988g89tszv": ("前漢書", ["01", "02", "26"], []),
    "988g25ri0x": ("後漢書", ["01"], []),
    "988g44mdch": ("三國志", ["03"], []),
    "995ejelvk0": ("全唐文", ["053"], ["decide-guards"]),
    "988g3f0wsu": ("史記", ["42"], ["decide-guards"]),
    "96mid1ogzk": ("四庫總目", ["01"], ["decide-guards"]),
    "98y6h42f41": ("朱楓林集", ["1"], []),
    # 12-20 SCADA 报零基准的活跃书：上古（24 册，只取 01 防整书超租约）、康熙字典／988g2xjmdl／988g7bsxsc（各 3 册，不给 --vol 全跑）
    "98y4ks162q": ("上古", ["01"], []),
    "988mhdsvsz": ("康熙字典", [], []),
    "988g2xjmdl": ("988g2xjmdl", [], []),
    "988g7bsxsc": ("988g7bsxsc", [], []),
}
BASE_BENCHES = ["cut-gate", "cut-2d"]
CV_REPO = "https://github.com/open-guji/open-guji-cv"
_VER = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def latest_cv() -> tuple[int, int, int]:
    out = subprocess.run(["git", "ls-remote", "--tags", CV_REPO], capture_output=True, text=True, timeout=120).stdout
    vs = [tuple(map(int, m.groups())) for ln in out.splitlines() if (m := _VER.match(ln.split("refs/tags/")[-1].strip()))]
    if not vs:
        sys.exit("查不到 cv 的正式版 tag")
    return max(vs)


def last_cv(bench: str, book: str) -> tuple[int, int, int] | None:
    r = subprocess.run(["guji", "bench", "show", bench, "--central", "--book", book, "--all-status"],
                       capture_output=True, text=True, timeout=300)
    for ln in r.stdout.splitlines():
        if "【不可比】" in ln:                        # 12-22：册集合／n 对不上基线的行不算「跑过了」（CV0 定）；无基线的算
            continue
        m = re.search(r"cv=(\d+)\.(\d+)\.(\d+)\s", ln + " ")
        if m:
            return tuple(map(int, m.groups()))     # 第一条＝最新（dev+g… 这类非正式版号不匹配，跳过）
    return None


def busy(bench: str, book: str) -> bool:
    r = subprocess.run(["guji_jobs", "ls", "--status", "queued,running", "--book-id", book, "--limit", "200"], capture_output=True, text=True, timeout=300)
    return any(f"bench {bench} " in ln for ln in r.stdout.splitlines())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--max", type=int, default=6)
    a = ap.parse_args()
    top = latest_cv()
    tag = "v%d.%d.%d" % top
    todo = []
    from guji_manager.bench import stale_feed as SF
    feed = SF.load()
    print("陈旧判定来源：" + ("CV0 的 metrics（契约第 4 节）" if feed is not None else "读不到 CV0 的 metrics → 未知，退回按 cv 版本落后判"))
    for book, (name, vols, extra) in BOOKS.items():
        for b in BASE_BENCHES + extra:
            have = last_cv(b, book)
            if feed is not None and SF.family_of(b):
                # 判陈旧只认 CV0 的判定（契约第 4 节），不另算：该书该族 STALE=0 不补；1／2 补；未知（没这一行／无基线）按「要补」，
                # 无记录的评测本来就没基线
                lv = SF.stale_of(feed, book, b)
                if lv == 0:
                    continue
                if lv is None and have is not None and have[:2] >= top[:2]:
                    continue
                todo.append((book, name, vols, b, have))
                continue
            if have is None or have[:2] < top[:2]:
                todo.append((book, name, vols, b, have))
    print(f"当前最新正式 cv {tag}；要补 {len(todo)} 项")
    n = 0
    for book, name, vols, b, have in todo:
        shown = "无记录" if have is None else "cv %d.%d.%d" % have
        print(f"  {name} {book} {b}：最新 {shown}")
        if a.submit and n < a.max and not busy(b, book):
            cmd = ["guji", "bench", "run", b, "--book", book, "--job", "--cv", tag, "--publish",
                   "--why", f"定期基准自查：{name} {b} 最新 {shown} 落后 {tag}"]
            if vols:
                cmd += ["--vol", ",".join(vols)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            print("    ", (r.stdout + r.stderr).strip().splitlines()[-1:] or r.returncode)
            n += 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
