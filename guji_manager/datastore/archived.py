# -*- coding: utf-8 -*-
"""整本归档的书：定时任务一律跳过（用户 12-30：「这个就是归档了，应该有某个地方设置，让收票任务直到看到归档就不看了」）。

唯一的开关是中心库登记表 ``archived_book``：有行＝已归档，跳过；登记行删掉（``guji db restore-book`` 全部核对通过后删）＝自动恢复处理。
每轮现读、不缓存。读不到（表还没建、网络）当没有归档书照跑：跳过只是省掉注定失败的活，读不到不能让所有书停摆。

归档后读者新提交的票照收（Worker 不拦），这里只数出来写进日志：不落、不删、不动游标。数目比见过的最大值少＝有人删了新票，要报。
"""
from __future__ import annotations

import sys


def _conn(conn):
    if conn is not None:
        return conn
    from .d1conn import connect
    return connect("main")


def load(conn=None) -> dict[str, dict]:
    """``{书号或工作区号: {ws, book, archived_at}}``；读不到返回 ``{}``。"""
    try:
        rows = _conn(conn).execute("SELECT ws, book, archived_at FROM archived_book").fetchall()
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 见模块说明：读不到照跑（没令牌时 connect 抛 SystemExit）
        print(f"[archived] 读不到归档登记（{type(e).__name__}: {str(e)[:200]}），当没有归档书照跑", flush=True)
        return {}
    out: dict[str, dict] = {}
    for ws, book, at in rows:
        rec = {"ws": ws, "book": book, "archived_at": at}
        out[ws] = rec
        out[book] = rec
    return out


def new_tickets(rec: dict, conn=None) -> int | None:
    """归档之后读者提交的网站票数（text_decision 读者行＋web_inbox 的精校票／改字意见）；读不到返回 None。"""
    try:
        c = _conn(conn)
        a = c.execute("SELECT count(*) FROM text_decision WHERE ws = ? AND level = 'reader' AND COALESCE(ingested_at, ts) >= ?",
                      [rec["ws"], rec["archived_at"]]).fetchone()
        b = c.execute("SELECT count(*) FROM web_inbox WHERE kind IN ('cellreview', 'charfix') AND book = ? AND received_at >= ?",
                      [rec["book"], rec["archived_at"]]).fetchone()
        # 01-01 06:40Z Worker v0.2.14 把 web_inbox 的 charfix／thread／fixstate 搬到 feedback／discuss_reply，表里只剩空壳，
        # 但 GET /v1/web/inbox 还照旧读得到：改字意见按接口数，与表里的取大的（搬迁前两处是同一批行，不能相加）
        cf = _charfix_after(rec)
        if cf is None:                                  # 接口读不到：数不出来，不当 0（当 0 会让守卫误报「票减少」）
            return None
        return int(a[0] or 0) + max(int(b[0] or 0), cf)
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 只是报数
        print(f"[archived] 数不了 {rec['book']} 归档后的新票（{type(e).__name__}: {str(e)[:200]}）", flush=True)
        return None


def _charfix_after(rec: dict) -> int | None:
    """归档之后的改字意见数（接口 ``GET /v1/web/inbox?kind=charfix``，ts 是毫秒）；读不到返回 None。"""
    try:
        from datetime import datetime
        from ..feedback import web_inbox as WI
        t0 = int(datetime.fromisoformat(str(rec["archived_at"]).replace("Z", "+00:00")).timestamp() * 1000)
        rows, _ = WI.fetch("charfix", book=rec["book"])
        return sum(1 for r in rows if int(r.get("ts") or 0) >= t0 and not WI.is_tombstone(r))
    except (Exception, SystemExit):  # noqa: BLE001 —— 只是报数
        return None


def skip_reason(rec: dict, n: int | None) -> str:
    tail = "归档后新网站票数读不到" if n is None else f"归档后新网站票 {n} 张（留在库里，不落）"
    return f"已归档（{rec['archived_at']}），跳过；{tail}"


def drop_alert(seen: dict, book: str, n: int | None) -> str:
    """``seen`` 是跨轮状态 ``{书: 见过的最大票数}``（就地更新）。比最大值少返回报警行，否则空串。"""
    if n is None:
        return ""
    top = int(seen.get(book) or 0)
    if n < top:
        return f"::error title=归档书新票减少 {book}::归档后新网站票从 {top} 张变成 {n} 张（归档书的票不该被删，查是谁删的）"
    seen[book] = n
    return ""


def keep_live(books: list[str], conn=None) -> list[str]:
    """书目里去掉整本归档的（给按书跑的核对、监控脚本用），去掉的打一行。"""
    arch = load(conn)
    gone = [b for b in books if b in arch]
    if gone:
        print(f"[archived] 已归档，跳过：{' '.join(gone)}", file=sys.stderr, flush=True)
    return [b for b in books if b not in arch]



GIT_SKIP_WHY = "书仓为真源（git 模式），定时任务读不到它的书仓，跳过；请在这本书自己的会话里带书仓跑（12-31 Sheldon：每个会话在自己项目里跑）"


def _spec():
    """jobs.spec（书号／短工作区名表）；晚绑定，免得 datastore 与 jobs 多一个 import 环。"""
    import importlib
    return importlib.import_module("guji_manager.jobs.spec")


def git_books(conn=None) -> set[str]:
    """中心库 ``db_meta`` 里登记为「书仓为真源」的工作区号（``guji db git-register`` 写的 ``git_ws:<ws>``）；读不到返回空集（照跑）。"""
    try:
        rows = _conn(conn).execute("SELECT key FROM db_meta WHERE key LIKE 'git_ws:%'").fetchall()
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 同 load：读不到不能让所有书停摆
        print(f"[archived] 读不到 git 模式登记（{type(e).__name__}: {str(e)[:200]}），照跑", flush=True)
        return set()
    out = {r[0][len("git_ws:"):] for r in rows}
    # 一本书两个名（北行日錄 beixing-guben＝988g7gsqhd 等）：登记了一个，两个都认
    WS_SHORT_IDS = _spec().WS_SHORT_IDS
    for alias, real in WS_SHORT_IDS.items():
        if alias in out or real in out:
            out |= {alias, real}
    return out
