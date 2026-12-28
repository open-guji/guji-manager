"""对账「新单没列就关卡」前核依据（GM2 12-28，GM3／GM4 查出 305 张 pipeline 自动关卡，关卡理由只有 pipeline）：
卡开着、新单上没有了，只有该格在中心库里有**够格的裁定事件**（人裁／读者票／带合格依据的 AI 级；`settle_sync.load_events` 口径，
AI 只看图、夹注暂停期的 AI 不算）才可以关；没有就保持开着，留给人看。读不到库＝一张也不关（宁可少关）。
`reconcile(..., has_basis=...)` 与 land／`guji pending reconcile` 共用。"""
from __future__ import annotations

import sys
from pathlib import Path


def basis_checker(ws, data, text_id: str, chapter: str, store):
    """返回 ``has_basis(item)->bool``；读不到库返回 None（调用方据此不关任何卡）。"""
    items = [r for r in store.items.values() if r.get("state") == "open"]
    withu = [r for r in items if r.get("u") is not None]
    if not withu:
        return lambda r: False
    try:
        from .._cv import central_marker
        from ..datastore.connect import connect
        from . import settle_sync as S
        wsid = str((central_marker(Path(ws)) or {}).get("ws") or "")
        if not wsid:
            raise OSError("没有中心库工作区标记")
        events = S.load_events(connect(), wsid, sorted({int(r["u"]) for r in withu}))
        aliases = S.alias_map_for(data)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 关卡前核依据：读不到裁定（{type(e).__name__}: {str(e)[:80]}），本次不关任何「新单没列」的卡", file=sys.stderr)
        return None
    by_u: dict[int, list[dict]] = {}
    for e in events:
        by_u.setdefault(int(e["u"]), []).append(e)
    ok = {r["id"] for r in withu if any(S.key_is_cell(e.get("key"), chapter, r["cell"], aliases) for e in by_u.get(int(r["u"]), ()))}
    return lambda r: r.get("id") in ok
