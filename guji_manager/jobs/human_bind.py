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
    from .._cv import iter_event_records       # 经 cv 的读口：并 decisions/（text_decision），events/ 里 confirm 旧镜像不采信
    n = 0
    for _f, r in iter_event_records(events_dir, gate=False):
        pl = r.get("payload") or {}
        tg = r.get("target") or {}
        if pl.get("level") == "human" and str(tg.get("book", book)) == str(book):
            n += 1
    return n


def stats(prod_book: Path, events_dir: Path, book: str, ai_pins: frozenset[str] | None = None) -> dict | None:
    """→ {events, human, ai_pin, human_unsplit, unbound:{状态:数}, unbound_events}；本册没有 char_decide 产物或没人裁事件 → None。

    产物里 AI 钉也标 provenance=human（没有 level）。``ai_pins``（``pin_level.ai_pin_keys``）给了：AI 钉记 ``ai_pin``，不进 ``human``；
    没给（None，跑单现场不回查中心库）：标 human 的格记 ``human_unsplit``（分不出 AI 钉），不进 ``human``，不当人裁计。"""
    ev = _human_events(events_dir, book)
    pages: dict[str, Path] = {}
    for step in reversed(STEP_DIRS):                 # 老名先放、新名覆盖
        d = prod_book / step
        if d.is_dir():
            for f in d.glob("p*.json"):
                pages[f.name] = f
    if not ev or not pages:
        return None
    human, ai_n, unsplit, unb, ids = 0, 0, 0, Counter(), set()
    from ..pin_level import HUMAN_UNSPLIT, human_kind
    for f in pages.values():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        d = d.get("char_decide") or d.get("seed_admit") or d
        for col in d.get("columns") or []:
            for c in col.get("chars") or []:
                k = human_kind(str(c.get("id") or ""), c.get("provenance") == "human", ai_pins, (c.get("evidence") or {}).get("pin_level"))
                if k == "human":
                    human += 1
                elif k == "ai":
                    ai_n += 1
                elif k == HUMAN_UNSPLIT:
                    unsplit += 1
                hu = (c.get("evidence") or {}).get("human_unbound")
                if hu:
                    unb[str(hu.get("status") or "?")] += 1
                    if hu.get("event"):
                        ids.add(hu["event"])
    return {"events": ev, "human": human, "ai_pin": ai_n, "human_unsplit": unsplit, "ai_pin_split": ai_pins is not None, "unbound": dict(unb), "unbound_events": len(ids)}


def message(st: dict) -> tuple[str, bool]:
    """→ (一行说明, 要不要 warn)。读到人裁事件而一格都没按人裁放行 → warn。"""
    un = sum(st["unbound"].values())
    bound = st["human"] + st.get("ai_pin", 0) + st.get("human_unsplit", 0)
    msg = f"人裁读回：事件 {st['events']} 条，按人裁放行 {st['human']} 格，绑不上 {un} 格 {st['unbound']}"
    if st.get("human_unsplit"):
        msg += f"（另有 {st['human_unsplit']} 格标 human，分不出 AI 钉，不计入人裁）"
    if st.get("ai_pin"):
        msg += f"（另有 {st['ai_pin']} 格是 AI 钉）"
    if bound == 0:
        msg += (" ⚠ 读到人裁却一格都没放行：多半事件没带框／u／指纹、重切后判 unanchored（人裁早于本次切分不采信）；"
                "先补锚档（anchor_backfill）或让事件带 u，再重跑")
        return msg, True
    return msg, un > 0
