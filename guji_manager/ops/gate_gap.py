# -*- coding: utf-8 -*-
"""日报：人裁写了但被 cv 换图源闸（RevGate）丢掉、同 u 又没有别的行顶着的格数（GM2 12-24）。只读。

用法：python -m guji_manager.ops.gate_gap [<工作区ID>…]   不给就查所有设了 source_rev 的书（现为康熙、史記、殿本）。不为 0 退出码 1。
口径：对每册设了 source_rev 的册，读 level=human／reader 的 confirm 行，用 cv 的 row_to_event_dict 还原，再过 RevGate；
被丢的按事件 id（去 ``~`` 后缀）和 u 看有没有别的行放行（衍生行 ~q~r／~u／~ra 算顶替）。悬空＝一条都没放行。"""
from __future__ import annotations

import collections
import json
import re
import sys
import tempfile
from pathlib import Path


def scan_ws(ws: str) -> dict:
    from open_guji_cv.core.decision_rows import row_to_event_dict
    from open_guji_cv.core.event_files import RevGate
    from ..decisions_client import DecisionsClient
    from ..land_web import _d1, q
    db, c = _d1(), DecisionsClient(branch="main")
    d, bks = Path(tempfile.mkdtemp()), []
    for r in q(db, "SELECT book, raw FROM books WHERE ws = ?", [ws]):
        if re.search(r"^source_rev:", r.get("raw") or "", re.M):
            (d / f"{r['book']}.yaml").write_text(r["raw"], encoding="utf-8")
            bks.append(str(r["book"]))
    if not bks:
        return {"ws": ws, "gated_books": 0, "dangling": 0}
    g = RevGate(d)
    live_ids: set = set()
    live_u: dict = collections.defaultdict(set)
    dropped: dict = {}
    for b in bks:
        for lv in ("human", "reader"):
            since = 0
            while True:
                rows, nxt, more = c.rows_page(ws, since_seq=since, level=lv, book=b, limit=1000)
                for x in rows:
                    if x.get("kind") != "confirm":
                        continue
                    try:
                        e = row_to_event_dict(x)
                    except Exception:  # noqa: BLE001
                        continue
                    if (e.get("payload") or {}).get("level") != "human":
                        continue
                    base = str(e["id"]).split("~", 1)[0]
                    if g.admits_dict(e):
                        live_ids.add(base)
                        live_u[b].add(x.get("u"))
                    else:
                        dropped[base] = (b, x.get("batch"), x.get("cell_key"), x.get("value"), x.get("u"))
                if not more:
                    break
                since = nxt
    from ..ai_hold import blocked_human
    dang_all = [v for k, v in dropped.items() if k not in live_ids and v[4] not in live_u[v[0]]]
    held = [v for v in dang_all if v[4] is not None and blocked_human(ws, v[0], int(v[4]))]     # 在不落人裁格.tsv 里＝有意挡住，不报
    dang = [v for v in dang_all if v not in held]
    per = collections.defaultdict(lambda: [0, 0, 0])               # 册 → [被丢, 悬空, 有意挡住]
    for v in dropped.values():
        per[v[0]][0] += 1
    for v in dang:
        per[v[0]][1] += 1
    for v in held:
        per[v[0]][2] += 1
    return {"按册（被丢,悬空,有意挡住；只列有被丢的册）": {b: x for b, x in sorted(per.items())},
            "有意挡住（不落人裁格.tsv）": len(held), "ws": ws, "gated_books": len(bks), "dropped": len(dropped), "dangling": len(dang),
            "by_batch": dict(collections.Counter(v[1] for v in dang).most_common(15))}


def main(argv=None) -> int:
    from ..land_web import _d1, q
    wss = list(argv if argv is not None else sys.argv[1:])
    if not wss:
        wss = [r["ws"] for r in q(_d1(), "SELECT DISTINCT ws FROM books WHERE raw LIKE '%source_rev:%'")]
    out = [scan_ws(w) for w in wss]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 1 if any(o["dangling"] for o in out) else 0


if __name__ == "__main__":
    sys.exit(main())
