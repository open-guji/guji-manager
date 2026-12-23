"""``guji seg check-pins``：规则生成的列格数钉跟模型切线比格数（只比、只列，不改格数）。

推库闸 ``datastore/derived_pins_gate`` 认的就是这里写进 ``input.check`` 的记录：
``{by: "model:<版>"|"eyes", n_slots: 核的时候钉几格, n_model, ts}``；核完再改格数，记录就不作数。
"""
from __future__ import annotations

from .datastore.derived_pins_gate import needs_check

AGREE, SEEN = "一致", "看过图"
DIFF, NO_CUTS = "不一致，要看图", "模型没切过，要看图"
PASSED = (AGREE, SEEN)


def slots_of(cells: list) -> int:
    """模型切线的格数，口径同 ``n_slots``：大字一格算一格，夹注一对（右 a 左 b）算一格，两边不等长取长的。

    夹注分段数（中间隔着大字的两段各取各的长边）。
    """
    total = a = b = 0
    for kind, *_ in cells:
        if kind == "a":
            a += 1
        elif kind == "b":
            b += 1
        else:
            total += 1 + max(a, b)
            a = b = 0
    return total + max(a, b)


def compare(pins: list[dict], cuts: dict[str, list], seen: set[str], books: set[str]) -> list[dict]:
    out = []
    for p in pins:
        if not needs_check(p) or (books and p["id"].split(":")[0] not in books):
            continue
        n, cells = p["expected"]["n_slots"], cuts.get(p["id"])
        m = None if cells is None else slots_of(cells)
        verdict = SEEN if p["id"] in seen else NO_CUTS if m is None else AGREE if m == n else DIFF
        out.append({"id": p["id"], "n_slots": n, "n_model": m, "verdict": verdict})
    return out


def stamp(pin: dict, row: dict, model: str, ts: str) -> dict:
    by = "eyes" if row["verdict"] == SEEN else f"model:{model}"
    check = {"by": by, "n_slots": row["n_slots"], "n_model": row["n_model"], "ts": ts}
    return {**pin, "input": {**(pin.get("input") or {}), "check": check}}
