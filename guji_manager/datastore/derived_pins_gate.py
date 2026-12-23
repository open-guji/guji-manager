"""规则生成的列格数钉（column-slots，``label_origin: derived``）必须先核过格数的推库闸（CV2 2026-12-23）。

起因：全上古文 83 条规则钉没跟图核过就入账，其中 9 条格数钉错；钉过的列按钉的格数切、不再套别的切法，
错一格整列都错，下游看到的却是「人定」。这里在推库这个共同出口卡一道，位置与用法同 ``pending_cands_gate``。

判法：这次推库**新增或改动**的 column-slots 行，``status=active`` 且 ``label_origin=derived``，没有 ``input.check``、
或 check 核的格数不是现在的 ``n_slots``（核完又改了格数）→ 拒推。库里没动的旧行不翻旧账；停用（retired）不拦；人钉不拦。

补法：``guji seg check-pins <模型切线表>``。只比格数、只列出来，不按模型改钉：模型也会错，不一致的列要看图。
"""
from __future__ import annotations

import json

TASK = "char-segmentation/column-slots"


class DerivedPinsRefused(RuntimeError):
    """规则生成的列格数钉没核过格数。"""


FIX = ("先 guji seg check-pins <模型切线表 jsonl> -w <工作区> --write 跟模型格数比对（一致的记上核过）；"
       "不一致或模型没切过的列看图，钉对的加 --seen 册:页:列，钉错的 guji seg unpin 停用或改格数后再核")


def needs_check(rec: dict) -> bool:
    if rec.get("status") != "active" or rec.get("label_origin") != "derived":
        return False
    n = (rec.get("expected") or {}).get("n_slots")
    if n is None:
        return False
    check = (rec.get("input") or {}).get("check")
    return not (isinstance(check, dict) and check.get("by") and check.get("n_slots") == n)


def check_push(ws: str, rows: list) -> list[dict]:
    """``rows``＝这次要插入／改动的 verdicts 行（Row）。"""
    bad: list[dict] = []
    for r in rows:
        if f"/verdicts/{TASK}/" not in f"/{r.src_path}":
            continue
        try:
            d = json.loads(r.raw)
        except ValueError:
            continue
        if isinstance(d, dict) and needs_check(d):
            bad.append({"ws": ws, "id": d.get("id"), "n_slots": d["expected"]["n_slots"]})
    return bad


def message(bad: list[dict], n: int = 12) -> str:
    shown = "；".join(f"{b['ws']}/{b['id']}（钉 {b['n_slots']} 格）" for b in bad[:n]) + (" …" if len(bad) > n else "")
    return f"{len(bad)} 条规则生成的列格数钉没核过格数，拒推：{shown}。{FIX}"
