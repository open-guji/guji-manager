"""跑完读回人裁绑定：事件读到几条、char_decide 产物里绑上几格、没绑上的按状态数（12-10，GM2，KX #23479）。

cv 把绑不上格的人裁写在格的 ``evidence.human_unbound``（``status``＝unanchored／review／void…，``event``＝事件 id），
绑上并放行的格 ``provenance == "human"``。纯函数，只读产物目录与事件目录。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

#: 人裁产物步（新名 char_decide，老名 seed_admit；并存时按页并认，新名优先）
STEP_DIRS = ("char_decide", "seed_admit")


def _human_events(events_dir: Path, book: str) -> int:
    """事件目录里本册 level=human 的 confirm 类事件行数（不去重，只看读到多少）。"""
    n = 0
    if not events_dir.is_dir():
        return 0
    for f in events_dir.glob("*.jsonl"):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if '"human"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                pl = r.get("payload") or {}
                tg = r.get("target") or {}
                if pl.get("level") == "human" and str(tg.get("book", book)) == str(book):
                    n += 1
    return n


def stats(prod_book: Path, events_dir: Path, book: str) -> dict | None:
    """→ {events, human, unbound:{状态:数}, unbound_events}；本册没有 char_decide 产物或没人裁事件 → None。"""
    ev = _human_events(events_dir, book)
    pages: dict[str, Path] = {}
    for step in reversed(STEP_DIRS):                 # 老名先放、新名覆盖
        d = prod_book / step
        if d.is_dir():
            for f in d.glob("p*.json"):
                pages[f.name] = f
    if not ev or not pages:
        return None
    human, unb, ids = 0, Counter(), set()
    for f in pages.values():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        d = d.get("char_decide") or d.get("seed_admit") or d
        for col in d.get("columns") or []:
            for c in col.get("chars") or []:
                if c.get("provenance") == "human":
                    human += 1
                hu = (c.get("evidence") or {}).get("human_unbound")
                if hu:
                    unb[str(hu.get("status") or "?")] += 1
                    if hu.get("event"):
                        ids.add(hu["event"])
    return {"events": ev, "human": human, "unbound": dict(unb), "unbound_events": len(ids)}


def message(st: dict) -> tuple[str, bool]:
    """→ (一行说明, 要不要 warn)。读到人裁事件而一格都没按人裁放行 → warn。"""
    un = sum(st["unbound"].values())
    msg = f"人裁读回：事件 {st['events']} 条，按人裁放行 {st['human']} 格，绑不上 {un} 格 {st['unbound']}"
    if st["human"] == 0:
        msg += (" ⚠ 读到人裁却一格都没放行：多半事件没带框／u／指纹、重切后判 unanchored（人裁早于本次切分不采信）；"
                "先补锚档（anchor_backfill）或让事件带 u，再重跑")
        return msg, True
    return msg, un > 0
