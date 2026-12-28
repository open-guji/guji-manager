#!/usr/bin/env python3
"""放行／不落表（ai_hold_guard.BLOCKS）里「删了行、没在 删行已核.txt 登记提交号」的清单（GM2 12-28，协调者令）。

  scripts/ai_hold_unregistered_deletes.py --limit 60            扫历史：每张表最近 N 次提交，按书列出没登记的删行（交书线登记或确认恢复）
  scripts/ai_hold_unregistered_deletes.py --range A..B --ci     CI 用：只看这段提交，有未登记删行就退出码 1（只提示缺登记，不挡别人推别的改动）

被删行＝上一版有、这一版没有、现在名单里也没有的行。登记＝把提交号（≥7 位）写进 tools/dianjiao/ai_hold/删行已核.txt。"""
import argparse
import collections
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from guji_manager import ai_hold_guard as G  # noqa: E402


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True, cwd=ROOT).stdout


def scan(limit=60, rng=None):
    d = G.DIR_REL
    ver = G.verified_set((ROOT / d / G.VERIFIED).read_text(encoding="utf-8"))
    out = []
    for name in sorted(G.BLOCKS):
        p = f"{d}/{name}"
        f = ROOT / p
        if not f.exists():
            continue
        cur = set(f.read_text(encoding="utf-8").splitlines())
        args = ["git", "log", "--format=%h"] + ([f"-{limit}"] if not rng else [rng]) + ["--", p]
        shas = sh(*args).split()
        for s in shas:
            if any(s.startswith(v[:7]) or v.startswith(s) for v in ver):
                continue
            par = sh("git", "rev-parse", "--verify", "-q", f"{s}^").strip()
            if not par:
                continue
            new = set(sh("git", "show", f"{s}:{p}").splitlines())
            old = sh("git", "show", f"{par}:{p}").splitlines()
            for l in old:
                if l not in new and l not in cur and l.strip() and not l.startswith("#"):
                    c = l.split("\t")
                    out.append((name, s, c[0] if len(c) > 1 else "", c[1] if len(c) > 2 else "", l))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--range")
    ap.add_argument("--ci", action="store_true")
    ap.add_argument("--tsv")
    a = ap.parse_args()
    rows = scan(a.limit, a.range)
    if a.tsv:
        Path(a.tsv).write_text("表\t提交\t书\t书id\t被删行\n" + "".join("\t".join(r[:4] + (r[4].replace("\t", " ⇥ "),)) + "\n" for r in rows), encoding="utf-8")
    by = collections.Counter((r[0], r[2] or "?") for r in rows)
    for (n, b), k in sorted(by.items()):
        print(f"{n}\t{b}\t{k}")
    cm = collections.Counter(r[1] for r in rows)
    print(f"共 {len(rows)} 行未登记，涉及 {len(cm)} 个提交", file=sys.stderr)
    if a.ci and rows:
        print("::warning::" + "；".join(f"{c} 删了 {k} 行" for c, k in cm.items()) + " 没在 删行已核.txt 登记（提交号≥7 位 + 依据）", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
