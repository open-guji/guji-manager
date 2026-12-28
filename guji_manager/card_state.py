"""待审卡／人裁「认不出」的判断（从 land_web、decision_ai_gap 下沉，免得 swap.booktext 经 ops.blank_regress 拉进 import 环）。

只依赖 decisions_client／reader_vote／textid／u_migrate：land_web、decision_ai_gap 反过来引这里。
"""
from __future__ import annotations

import json

from .textid import WS_ALIAS

NOCHAR_KINDS = ("figure", "unrec", "damaged")      # 人裁「认不出／图片格／破损」：没有字，但也是裁定——AI 的字不能盖它


def _vnorm(vol) -> str:
    return str(vol or "").lstrip("0") or "0"


def _cell_norm(a) -> str:
    a = str(a or "").strip()
    return a.split(":", 1)[1] if a.count(":") == 3 else a


def open_cards(db, ws: str, us, cells=None) -> dict[tuple[str, int], dict]:
    """格上开着的待审卡 → {(册, u): {at, since, id}}（pending_live state=open，小表；按 u 分批）。卡「最后动作时间」＝max(at, recheck_since)：
    pending add 会把旧卡同 id 重开、src 不变，所以按最后动作（重开）时间判，不看建卡时间或来源（QTW 12-24）。"""
    out: dict = {}
    want = sorted({int(u) for u in us if u is not None})
    for ch in chunks(want, 500):
        for r in q(db, "SELECT item_id, vol, u, at, recheck_since FROM pending_live WHERE ws = ? AND state = 'open' "
                       "AND u IN (SELECT value FROM json_each(?))", [ws, json.dumps(ch)]):
            if r.get("u") is None:
                continue
            k = (_vnorm(r["vol"]), int(r["u"]))
            t = max(str(r.get("at") or ""), str(r.get("recheck_since") or ""))
            if k not in out or t > out[k]["t"]:
                out[k] = {"t": t, "id": r["item_id"]}
    # u 为空的开着的卡（QTW 12-25 全唐文 049 22:9:4：开卡时本机没拉账，没盖上 u）：按 (册, 格址) 也认，键为 (册, "a:列:格")
    want_cells: dict[str, set] = {}
    for vol, a in (cells or ()):
        want_cells.setdefault(_vnorm(vol), set()).add(_cell_norm(a))
    for vol, cs in want_cells.items():
        for ch in chunks(sorted(cs), 400):
            for r in q(db, "SELECT item_id, vol, cell, at, recheck_since FROM pending_live WHERE ws = ? AND state = 'open' AND u IS NULL "
                           "AND cell IN (SELECT value FROM json_each(?))", [ws, json.dumps(ch)]):
                if _vnorm(r["vol"]) != vol:
                    continue
                k = (vol, _cell_norm(r["cell"]))
                t = max(str(r.get("at") or ""), str(r.get("recheck_since") or ""))
                if k not in out or t > out[k]["t"]:
                    out[k] = {"t": t, "id": r["item_id"]}
    return out


def _d1():
    from .datastore.d1conn import HttpBackend
    return HttpBackend()


def q(db, sql: str, params=()) -> list[dict]:
    cols, rows = db.read(sql, list(params))
    return [dict(zip(cols, r)) for r in rows]


def chunks(xs, n=90):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def ws_of(db, text_id: str) -> str:
    if q(db, "SELECT ws FROM workspaces WHERE ws = ?", [text_id]):
        return text_id
    return WS_ALIAS.get(text_id, text_id)


def pull_decisions(dc, ws: str, level: str, kinds: tuple = ("confirm",)) -> list[dict]:
    out, cur = [], 0
    while True:
        rows, cur, more = dc.rows_page(ws, since_seq=cur, level=level)
        out += [r for r in rows if r.get("kind") in kinds and r.get("unit", "cell") == "cell" and r.get("u") is not None]
        if not more:
            return out


def vol_of(book: str, names) -> str | None:
    from .u_migrate import book_of_prefix
    b = str(book or "")
    return b if b in names else book_of_prefix(b, list(names))
