#!/usr/bin/env python3
"""换包回退核查：对 book-text dev 上近 N 小时的「换包」提交，逐格（按 u）比换前换后的字，
列出「换前字＝最新人裁、换后不是」的格（人裁被退回）、以及有字变 □ 的格。只读。用法：
  swap_regress_check.py --book-text <检出> [--since '2 days ago'] [--data ~/.guji-data/main] [--out x.tsv]
人裁取 <data>/<ws>/feedback/decisions/<册>.jsonl（db pull 的 text_decision 缓存）里 kind=confirm、level=human 的最新一条（按 u）。"""
import argparse, json, subprocess, sys, re
from pathlib import Path

def git(src, *a):
    return subprocess.run(["git", "-C", str(src), *a], capture_output=True, text=True).stdout

def cells(txt):
    d = json.loads(txt)
    out = {}
    for pg in d.get("pages", []):
        for col in pg.get("columns", []):
            for x in col.get("cells", []):
                if x.get("u") is not None:
                    out[x["u"]] = (x.get("a"), x.get("c"))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book-text", required=True)
    ap.add_argument("--since", default="2 days ago")
    ap.add_argument("--data", default=str(Path.home() / ".guji-data/main"))
    ap.add_argument("--out", default="swap_regress.tsv")
    a = ap.parse_args()
    bt = a.book_text
    log = git(bt, "log", "origin/dev", f"--since={a.since}", "--format=%H\t%s", "--grep=换包").splitlines()
    rows, summary = [], []
    for line in log:
        h, subj = line.split("\t", 1)
        files = [f for f in git(bt, "show", "--name-only", "--format=", h).splitlines() if f.endswith(".char.json")]
        for f in files:
            m = re.match(r"Book/\w/\w/\w/(\w+)/default/(.+)\.char\.json$", f)
            if not m:
                continue
            tid, vol = m[1], m[2]
            try:
                old = cells(git(bt, "show", f"{h}^:{f}")); new = cells(git(bt, "show", f"{h}:{f}"))
            except Exception:
                continue
            dec = {}
            nonchar = set()     # 人裁为「无法识别／图」等非字判定的 u：新包出 □ 属正确，不算「有字变□」
            for ws in Path(a.data).iterdir():
                p = ws / "feedback/decisions" / f"{vol}.jsonl"
                if ws.name == tid and p.exists():
                    for ln in open(p, encoding="utf-8"):
                        r = json.loads(ln)
                        if r.get("level") == "human" and r.get("u") is not None and r.get("kind") in ("figure", "unrec", "none", "nochar_ack"):
                            nonchar.add(r["u"])
                        if r.get("kind") == "confirm" and r.get("level") == "human" and r.get("u") is not None and r.get("value"):
                            if r["u"] not in dec or r["ts"] >= dec[r["u"]][1]:
                                dec[r["u"]] = (r["value"], r["ts"])
            lost = hum = 0
            for u, (addr, c) in new.items():
                oc = old.get(u, (None, None))[1]
                if u in dec and c != dec[u][0] and oc == dec[u][0]:
                    hum += 1; rows.append((h[:10], tid, vol, u, addr, oc, c, dec[u][0], "人裁被退回"))
                elif oc and oc != "□" and c == "□" and u not in nonchar:
                    lost += 1; rows.append((h[:10], tid, vol, u, addr, oc, c, "", "有字变□"))
            summary.append((tid, vol, h[:10], len(new), hum, lost))
    with open(a.out, "w", encoding="utf-8") as fo:
        fo.write("commit\ttext\tvol\tu\taddr\told\tnew\thuman\twhy\n")
        for r in rows:
            fo.write("\t".join(str(x) for x in r) + "\n")
    for s in summary:
        print("\t".join(str(x) for x in s))
    print(f"共 {len(summary)} 册次，人裁被退回 {sum(s[4] for s in summary)} 格，有字变□ {sum(s[5] for s in summary)} 格 → {a.out}")
    return 1 if any(s[4] for s in summary) else 0

if __name__ == "__main__":
    sys.exit(main())
