"""撤账校准登记表的行并登记删行闸（GM2 12-27）：撤行 → 提交 → 把这次提交号写进 删行已核.txt → 再提交，一步做完，不靠人记。

用法（缺省只预演，不改文件）：
  python -m guji_manager.account_release --key 988g25ri0x:2:页:7 --key 988g25ri0x:2:u:99:换图 \\
      --evidence "CV0 核对记录：ai-team domain/CV/A22/…" [--apply] [--push]

``--key`` 写 ``ws:册:粒度:键[:原因里含的字]``；同页有多行（多原因）时，原因片段只撤匹配的那一行，不写就撤该页全部行。
``--evidence`` 必填：核对记录出处（换图待核凭 CV0 核对记录；其他状态写谁核的、核了什么）。
闸的规矩：掉一成以上的删行要在 删行已核.txt 登记提交号才放；这里登记的就是撤行那次提交的号。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import account_registry as R

VERIFIED_F = R._DIR / "删行已核.txt"


def _match(row: list[str], keys: list[tuple]) -> bool:
    for ws, vol, grain, key, why in keys:
        if row[1] == ws and R._vol(row[2]) == R._vol(vol) and row[3] == grain and row[4] == str(int(key)) and (not why or why in row[6]):
            return True
    return False


def plan(rows: list[list[str]], keys: list[tuple]) -> tuple[list[list[str]], list[list[str]]]:
    keep, gone = [], []
    for r in rows:
        (gone if _match(r, keys) else keep).append(r)
    return keep, gone


def _git(*a, cwd: Path) -> str:
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(a)} 失败：{r.stderr.strip()[:200]}")
    return r.stdout.strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", action="append", required=True)
    ap.add_argument("--evidence", required=True, help="核对记录出处（必填）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--push", action="store_true")
    a = ap.parse_args(argv)
    keys = []
    for k in a.key:
        p = k.split(":", 4)
        if len(p) < 4 or p[2] not in ("页", "u"):
            raise SystemExit(f"--key 写法 ws:册:页|u:键[:原因片段]，收到 {k}")
        keys.append((p[0], p[1], p[2], p[3], p[4] if len(p) > 4 else ""))
    rows = [r for r in R._rows(R.REGISTRY_F, len(R.HEADER))]
    keep, gone = plan(rows, keys)
    print(f"登记表 {len(rows)} 行，将撤 {len(gone)} 行，剩 {len(keep)} 行")
    unmatched = [k for k in keys if not any(_match(r, [k]) for r in rows)]
    if unmatched:
        raise SystemExit(f"这些 --key 在登记表里一行都没有：{unmatched}")
    if not a.apply:
        for r in gone[:20]:
            print("  撤", r[1], r[2], r[3], r[4], r[5])
        print("（预演；加 --apply 才改文件并提交）")
        return 0
    root = R.REGISTRY_F.parents[3]
    R.write(keep)
    _git("add", str(R.REGISTRY_F), cwd=root)
    _git("commit", "-qm", f"账校准登记表撤 {len(gone)} 行：{a.evidence[:60]}", cwd=root)
    sha = _git("rev-parse", "HEAD", cwd=root)
    with open(VERIFIED_F, "a", encoding="utf-8") as fh:
        fh.write(f"{sha[:10]} 账校准登记表.tsv 撤行 {len(gone)} 行：{a.evidence}\n")
    _git("add", str(VERIFIED_F), cwd=root)
    _git("commit", "-qm", f"删行已核：登记 {sha[:8]}（账校准登记表撤 {len(gone)} 行）", cwd=root)
    print(f"已撤 {len(gone)} 行并登记 {sha[:10]}")
    if a.push:
        _git("push", "origin", "HEAD:dev", cwd=root)
        print("已推 dev")
    return 0


if __name__ == "__main__":
    sys.exit(main())
