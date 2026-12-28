"""换包前后的待审卡数 → progress_metric（GM2 12-28，GM3 每晚核对用；写法同「被拦张数」）。

section=review；key=swap_pending_before／swap_pending_after；每册一行（同册覆盖＝最近一次换包）；value＝该册开着的待审卡数（pending_live state=open）。
读不到记「缺」（value 空、value_text='缺'），不写 0；换包没成（没对账完）时「后」也记「缺」，免得留着上一次的数。"""
from __future__ import annotations

import sys

from ..review import reopen_metrics as RM


def open_count(text_id: str, chapter: str) -> int | None:
    """这册现在开着的待审卡数；读不到返回 None。"""
    from . import chapter_variants
    from ..char_track import _http_query
    vs = chapter_variants(chapter)
    try:
        rows = _http_query("SELECT count(*) FROM pending_live WHERE ws = ? AND state = 'open' AND vol IN (%s)" % ",".join("?" * len(vs)), [text_id, *vs])
        return int(rows[0][0])
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 读不到 {text_id}:{chapter} 的待审卡数（{type(e).__name__}: {str(e)[:100]}）", file=sys.stderr)
        return None


def record(text_id: str, chapter: str, which: str, n: int | None) -> bool:
    assert which in ("before", "after")
    return RM.emit(text_id, chapter, f"swap_pending_{which}", "换包" + ("前" if which == "before" else "后") + "待审卡数", n)
