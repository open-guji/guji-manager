#!/usr/bin/env python3
"""每日检查：把各次收票存下的「都不是／看不清」点选（$GUJI_NONE_VOTE_DIR，缺省 ~/.guji/none_vote/）重核一遍，只报警不改任何东西。
用法：python scripts/none_vote_daily.py [--days 30] [--book-text 检出根]；退出码 0 无事，3 有漏挂，4 读不到书文等失败。"""
import argparse, glob, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from guji_manager.ops import none_vote_check as N, none_vote_gate as G

ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=30)
ap.add_argument("--book-text", default=None)
a = ap.parse_args()
cut = time.time() - a.days * 86400
votes, seen = [], set()
for f in sorted(glob.glob(str(G.save_dir() / "*.tsv"))):
    if os.path.getmtime(f) < cut:
        continue
    for v in N.votes_from_tsv(f):
        k = (v.get("ws"), v["vol"], v["cell"], v["u"], v["choice"])
        if k not in seen:
            seen.add(k); votes.append(v)
print(f"重核 {len(votes)} 格点选（近 {a.days} 天存档）", file=sys.stderr)
sys.exit(G.gate_votes(votes, book_text=a.book_text, label="daily", save=False) if votes else 0)
