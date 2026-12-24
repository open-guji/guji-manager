"""旧册名（002 而不是 2）的用户裁定漏迁扫描（GM2 12-24，CV4 发现脉经 18 条）。

只读。一个工作区：取 books 表里的现行册名，把 human／reader 行里册名不在现行名单、但按数字能对上某现行册的当「旧册名行」；
旧册名行（非 ~u／~mv 派生）若在现册名下找不到「同 u、同 kind、同字」的行，算漏迁。reader 行只数本人（名单见 owner_ids，缺名单走内置旧名单并告警）。
被较新的人裁顶替（现册名下同 u、同 kind、ts 更晚、字不同）的单列，补迁时不补。

用法：python -m guji_manager.ops.rebook_gap <ws…> [--out 目录]    输出计数；--out 给了就另存逐条 json（含号，不进仓）。
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path


def norm(b: str) -> str:
    return str(int(b)) if str(b).isdigit() else str(b)


def scan(ws: str, client=None, db=None) -> dict:
    from guji_manager import land_web as L, owner_ids as O
    from guji_manager.decisions_client import DecisionsClient
    c = client or DecisionsClient(branch="main")
    db = db or L._d1()
    cur = {r["book"] for r in L.q(db, "select book from books where ws=?", [ws])}
    curn = {norm(b): b for b in cur}
    rows = []
    for lv in ("human", "reader"):
        rows += c._ws_level_rows(ws, lv)
    mem = O.member_codes()
    live = collections.defaultdict(list)
    for r in rows:
        if r["book"] in cur:
            live[(r["book"], r["u"], r["kind"])].append(r)
    old = [r for r in rows if r["book"] not in cur and norm(r["book"]) in curn]
    derived = lambda r: "~u" in r["id"] or "~mv" in r["id"]
    owner = lambda r: any(m in str(r.get("submitted_by") or "") for m in mem)
    out = {"ws": ws, "旧册名行": len(old), "派生": sum(derived(r) for r in old), "漏迁": [], "被较新顶替": [], "已有": 0}
    for r in old:
        if derived(r) or r["u"] is None:
            continue
        if r["level"] == "reader" and not owner(r):
            continue
        nb = curn[norm(r["book"])]
        cands = live.get((nb, r["u"], r["kind"]), [])
        if any(x["value"] == r["value"] for x in cands):
            out["已有"] += 1
            continue
        if r["kind"] != "confirm":
            # 切线／不是字等：值不是「字」，只看现册名下同 u 同 kind 有没有行；有（不论值）就不补，免得盖过较新的判断
            if cands:
                out["已有"] += 1
                continue
            out["漏迁"].append({**r, "new_book": nb})
            continue
        newer = [x for x in cands if x["ts"] > r["ts"] and x["value"] != r["value"] and x["level"] in ("human", "reader")]
        (out["被较新顶替"] if newer else out["漏迁"]).append({**r, "new_book": nb})
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    outd = None
    if "--out" in a:
        i = a.index("--out"); outd = Path(a[i + 1]); del a[i:i + 2]
    for ws in a:
        s = scan(ws)
        cnt = collections.Counter((r["level"], r["book"], r["kind"]) for r in s["漏迁"])
        print(f"{ws}: 旧册名行 {s['旧册名行']}（派生 {s['派生']}），已有 {s['已有']}，漏迁 {len(s['漏迁'])}，被较新顶替 {len(s['被较新顶替'])}")
        for k, v in sorted(cnt.items()):
            print("   ", k, v)
        if outd:
            outd.mkdir(parents=True, exist_ok=True)
            (outd / f"{ws}.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
