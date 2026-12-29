# -*- coding: utf-8 -*-
"""给已有人裁补锚另写一份（GM2 12-24）：``guji decision reanchor <工作区> <旧id…> [--apply]``。

起因：锚缺 ``source_rev`` 的人裁被 cv 换图源闸静默丢掉（康熙整簇 295 格、殿本 690 格悬空）。同 id 重推被当重复忽略，所以另写一行：
新 id ``<旧id>~ra``、批 ``<旧批>~ra``，字、点选时间、level、来源、note、标记全照抄旧行，**只补** 锚里的 ``source_rev``（取这册 yaml 现行值）
和可选的 ``space``，extra 里记 ``reanchor_of=<旧id>``。旧行不动。默认干跑。不改字、不改 level、不改时间。
旧行锚已带现行 source_rev 的（没被闸丢）不写；册没设 source_rev 的不写。"""
from __future__ import annotations
from . import waive as _waive

import copy
import json
import sys
from . import human_legacy


def build(ws: str, old_ids: list[str], space: str | None = None) -> tuple[list[dict], list[tuple[str, str]]]:
    """→ (新事件 dict 列表, [(旧id, 跳过原因)])。"""
    from ._cv import decision_row_to_event
    from .artifact_human import book_source_revs
    from .land_web import _d1, q
    revs = book_source_revs(ws)
    db = _d1()
    evs, skip = [], []
    for oid in old_ids:
        rows = q(db, "SELECT * FROM text_decision WHERE ws = ? AND id = ?", [ws, oid])
        if not rows:
            skip.append((oid, "库里没有这个 id"))
            continue
        row = dict(rows[0])
        if isinstance(row.get("extra"), str):
            row["extra"] = json.loads(row["extra"] or "{}")
        book = str(row.get("book") or "")
        rev = revs.get(book)
        if rev is None:
            skip.append((oid, f"册 {book} 没设 source_rev，不用补"))
            continue
        from .ai_hold import blocked_human
        if row.get("u") is not None and blocked_human(ws, book, int(row["u"])):
            skip.append((oid, "这格在不落人裁格.tsv（有意不补锚）"))
            continue
        e = decision_row_to_event(row)
        t = e.setdefault("target", {})
        a = t.setdefault("anchor", {}) if isinstance(t.get("anchor"), (dict, type(None))) else {}
        if t.get("anchor") is None:
            t["anchor"] = a
        if a.get("source_rev") is not None and int(a["source_rev"]) == rev:
            skip.append((oid, "锚已带现行 source_rev"))
            continue
        if a.get("u") is None and row.get("u") is not None:
            a["u"] = int(row["u"])
        if t.get("key") in (None, "") and row.get("cell_key"):
            t["key"] = row["cell_key"]
        t.setdefault("step", "char_decide")
        t.setdefault("unit", row.get("unit") or "cell")
        t.setdefault("book", book)
        a["source_rev"] = rev
        if space:
            a["space"] = space
        p = e.setdefault("payload", {})
        p["reanchor_of"] = oid
        human_legacy.carry(p, oid)
        e["id"] = oid + "~ra"
        e["batch"] = (row.get("batch") or "") + "~ra"
        evs.append(e)
    return evs, skip


def check_same(old_row: dict, new_row: dict) -> list[str]:
    """字、level、时间、by 必须与旧行一致（命令的不变量，写前再核一次）。"""
    return [k for k in ("value", "level", "ts", "u", "cell_key", "submitted_by") if old_row.get(k) != new_row.get(k)]


def run(ws: str, ids: list[str], apply: bool = False, space: str | None = None) -> int:
    from ._cv import decision_event_to_row
    from .decisions_sync import submit_events
    from .land_web import _d1, q
    evs, skip = build(ws, ids, space)
    for oid, why in skip:
        print(f"跳过 {oid}：{why}")
    bad = 0
    for e in evs:
        old = dict(q(_d1(), "SELECT * FROM text_decision WHERE ws = ? AND id = ?", [ws, e["payload"]["reanchor_of"]])[0])
        new = decision_event_to_row(e, ws)
        diff = check_same(old, new)
        if diff:
            bad += 1
            print(f"✗ {e['id']}：与旧行不一致的字段 {diff}，拒写")
        else:
            a = e["target"]["anchor"]
            print(f"{e['id']}  {new['cell_key']} {new['value']} level={new['level']}  锚 source_rev={a.get('source_rev')}")
    if bad:
        return 1
    if not apply:
        print(f"（演练，没写；{len(evs)} 条；加 --apply 才写）")
        return 0
    if not evs:
        return 0
    import os
    _waive.internal("anchor_check_allow", "reanchor 补锚照抄旧行的框，旧框本来就可能与现行切分不同")
    res = submit_events(ws, [copy.deepcopy(e) for e in evs], by="GM2-reanchor")
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], [a for a in sys.argv[2:] if not a.startswith("--")], "--apply" in sys.argv))
