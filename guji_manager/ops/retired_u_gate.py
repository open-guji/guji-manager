"""标 main 闸：身份账现行号落在 book-text 的 u_retired（作废号）里＝作废号被用了（GM2 12-28，汉书 31 第 2 页 u30606–30615 事件）。

作废号不许复活、不许再发（book-text check_u_continuity）。入账那关（uid/booktext.check_revive）有逃生口时被绕过的号，
会随主包一路进书文。这里在标 main 时再核一遍：这册账的**现行** u 与 book-text（main＋dev）的 ``u_retired`` 有交集就拦。
没出过书文的册（确认 absent）放行；读不到书文／账＝没查成，不当通过，拦（给理由才放）。放行：``--allow-retired-u <理由>``（逐册）。
"""
from __future__ import annotations

from pathlib import Path


def hits(current: dict[str, int], retired: set[int]) -> list[tuple[str, int]]:
    """[(格号, u)]：现行 格号→u 里 u 在作废集里的。"""
    return sorted(((a, int(u)) for a, u in current.items() if int(u) in retired), key=lambda t: t[1])


def problems(book: str, ws_id: str, *, read_ledger=None, read_bt=None) -> list[str]:
    """返回问题列表（空＝过）。``read_ledger(ws, book)->lines``、``read_bt(book)->BookTextState|None`` 可注入（测试）。"""
    from ..uid.ledger import Ledger
    try:
        bt = (read_bt or _read_bt)(book, ws_id)
    except Exception as e:  # noqa: BLE001      （含 BookTextUnreadable：读不到＝没查成，不当通过）
        return [f"{book}：读 book-text 出错（{type(e).__name__}: {e}），作废号没查成"]
    if bt is None:
        return []                      # 确认没有这册书文（新书／没出过书文）：没有作废号可撞
    try:
        lines = (read_ledger or _read_ledger)(ws_id, book)
    except Exception as e:  # noqa: BLE001
        return [f"{book}：读身份账出错（{type(e).__name__}: {e}），作废号没查成"]
    cur = Ledger(book, None, lines).current()
    hs = hits(cur, bt.retired)
    if not hs:
        return []
    lst = "、".join(f"u{u}@{a}" for a, u in hs[:12])
    return [f"{book}：身份账现行号里有 {len(hs)} 个在 book-text 的 u_retired（作废号被用了）：{lst}{'…' if len(hs) > 12 else ''}"]


def _read_bt(book: str, ws_id: str):
    from ..uid import booktext as BT
    return BT.load(book, ws_id)


def _read_ledger(ws_id: str, book: str):
    import json
    from ..datastore.d1conn import connect
    from ..datastore.sqlsource import SqlSource
    src = SqlSource(connect())
    return sorted((json.loads(x["raw"]) for x in src.rows("uid_ledger", ws=ws_id)
                   if str(x["book"]).lstrip("0") == str(book).lstrip("0")), key=lambda d: str(d.get("ts")))
