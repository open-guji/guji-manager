"""advance 后：这次退役（gone）的 u 上还挂着多少人裁／人钉／待审条目（只报不改）。

起因（12-22 左行单行小注 b-only 方案）：切分不再发假 a 格时，那格的 u 记 gone；按 u 绑的人裁、人钉留在事件里成孤儿
（不再绑格，不影响出字），待审条目也会指向已不存在的格。manager 没有自动撤的口径（作废、转待审要看清单由书线定），
所以先让 advance 报出数目，书线好有数。"""
from __future__ import annotations

import json
from pathlib import Path


def gone_us(lines) -> list[int]:
    """账行（advance 新入的）lineage 里记 gone 的 u。"""
    out: set[int] = set()
    for d in lines:
        for x in d.get("lineage") or []:
            if x.get("gone") and x.get("u") is not None:
                out.add(int(x["u"]))
    return sorted(out)


def into_us(lines) -> list[int]:
    """账行 lineage 里记 into（并进别的 u）的 u。"""
    out: set[int] = set()
    for d in lines:
        for x in d.get("lineage") or []:
            if x.get("into") is not None and x.get("u") is not None:
                out.add(int(x["u"]))
    return sorted(out)


def count_hangers(gone: set[int], events, items: list[dict], counts_as_pin, is_human) -> dict:
    """纯函数。events：事件对象（带 target.anchor.u）；items：待审条目各取最新一版的 dict。"""
    ruling = pin = 0
    for e in events:
        a = (e.target.anchor or {})
        u = a.get("u")
        if isinstance(u, int) and not isinstance(u, bool) and u in gone and is_human(e):
            if counts_as_pin(e):
                pin += 1
            else:
                ruling += 1
    pend = sum(1 for d in items if d.get("state") in ("open", "resolved") and d.get("u") in gone)
    return {"human": ruling, "pin": pin, "pending": pend}


def report(book: str, gone: list[int], *, root=None) -> dict | None:
    """读本机数据目录的事件和待审条目文件；读不了返回 None（不影响 advance）。"""
    if not gone:
        return {"gone": 0, "human": 0, "pin": 0, "pending": 0}
    try:
        from .. import u_migrate as M
        from .._cv import EventLog, chapter_of
        from ..feedback.levels import counts_as_pin
        from ..feedback.web_votes import HUMAN_VS
        log = EventLog()
        fb = Path(log.events_dir).parent
        pre = f"{book}:"
        evs = [e for e in log.iter_all(raw=True) if str(e.target.key).startswith(pre)]
        items: list[dict] = []
        ch = chapter_of(book, None)
        for f in (M.item_files(fb, ch) if ch else []):
            last: dict = {}
            for line in open(f, encoding="utf-8"):
                if line.strip():
                    d = json.loads(line)
                    last[d["id"]] = d
            items += list(last.values())
        r = count_hangers(set(gone), evs, items, counts_as_pin,
                          lambda e: M.is_human_cell(e, HUMAN_VS, counts_as_pin))
    except Exception:  # noqa: BLE001  只是报告，读不了不拦 advance
        return None
    return {"gone": len(gone), **r}
