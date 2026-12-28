"""标 main 闸：身份账现行号落在 book-text 的 u_retired（作废号）里＝作废号被用了（GM2 12-28，汉书 31 第 2 页 u30606–30615 事件）。

作废号不许复活、不许再发（book-text check_u_continuity）。入账那关（uid/booktext.check_revive）有逃生口时被绕过的号，
会随主包一路进书文。这里在标 main 时再核一遍：这册账的**现行** u 与 book-text（main＋dev）的 ``u_retired`` 有交集就拦。
没出过书文的册（确认 absent）放行；读不到书文／账＝没查成，不当通过，拦（给理由才放）。\n12-28 分类：gone（书文里这格已删）只提示；并入别号还在用／来路没记才拦。放行：``--allow-retired-u <理由>``（逐册），理由与清单写进指针。
"""
from __future__ import annotations

from pathlib import Path


def hits(current: dict[str, int], retired: set[int]) -> list[tuple[str, int]]:
    """[(格号, u)]：现行 格号→u 里 u 在作废集里的。"""
    return sorted(((a, int(u)) for a, u in current.items() if int(u) in retired), key=lambda t: t[1])


def classify(book: str, ws_id: str, *, read_ledger=None, read_bt=None) -> dict:
    """{"block": [...], "hint": [...], "unread": [...]}（都是 (格号, u, 说明)；unread 是没查成的原因）。

    作废号的来路（book-text u_retired）：
    - ``{u, gone}``＝书文里这格已删（非字／切分错等，格还在包里，账跟 main 包走）→ 只提示，不拦（12-28：全唐文 4,913、殿本 22 都是这类）；
    - ``{u, into}``＝并入了别的号，账现行格却还在用这个号 → 拦；
    - 来路没记（旧写法纯数字）→ 按拦处理（来路不明，放行要给理由）。"""
    from ..uid.ledger import Ledger
    try:
        bt = (read_bt or _read_bt)(book, ws_id)
    except Exception as e:  # noqa: BLE001      （含 BookTextUnreadable：读不到＝没查成，不当通过）
        return {"block": [], "hint": [], "unread": [f"{book}：读 book-text 出错（{type(e).__name__}: {e}），作废号没查成"]}
    if bt is None:
        return {"block": [], "hint": [], "unread": []}      # 确认没有这册书文（新书／没出过书文）：没有作废号可撞
    try:
        lines = (read_ledger or _read_ledger)(ws_id, book)
    except Exception as e:  # noqa: BLE001
        return {"block": [], "hint": [], "unread": [f"{book}：读身份账出错（{type(e).__name__}: {e}），作废号没查成"]}
    cur = Ledger(book, None, lines).current()
    into = getattr(bt, "retired_into", {}) or {}
    known = getattr(bt, "retired_known", None)
    out = {"block": [], "hint": [], "unread": []}
    for a, u in hits(cur, bt.retired):
        if u in into:
            out["block"].append((a, u, f"并入 u{into[u]} 后账上还在单独用"))
        elif known is not None and u not in known:
            out["block"].append((a, u, "来路没记"))
        else:
            out["hint"].append((a, u, "书文里这格已删（gone）"))
    return out


def problems(book: str, ws_id: str, **kw) -> list[str]:
    """拦标 main 的问题列表（空＝过）。只含「并入别号还在用／来路没记／没查成」；gone 类只提示（见 ``hint_line``）。"""
    return problems_of(book, classify(book, ws_id, **kw))


def problems_of(book: str, r: dict) -> list[str]:
    out = list(r["unread"])
    if r["block"]:
        lst = "、".join(f"u{u}@{a}（{w}）" for a, u, w in r["block"][:12])
        out.append(f"{book}：身份账现行号里有 {len(r['block'])} 个是 book-text 作废号且不是单纯删格：{lst}{'…' if len(r['block']) > 12 else ''}")
    return out


def hint_line(book: str, ws_id: str, **kw) -> str | None:
    """gone 类的提示一行（不拦、不列清单）；没有返回 None。"""
    n = len(classify(book, ws_id, **kw)["hint"])
    return f"{book}：账现行号里有 {n} 个在 book-text 里是「格已删」的作废号（正常：非字／切分错的格还在包里），不拦" if n else None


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
