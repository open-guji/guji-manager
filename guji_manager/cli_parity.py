"""`guji pending-parity`：对账「网站待审数＝中心库 open 数」（清理计划 v2，2026-11-28）。

    guji pending-parity [--site https://www.openguji.com] [--books a,b] [--json]

按（书, 册）比：中心库 ``pending_current`` 里 ``state='open'`` 的条目数，对 Worker ``/v1/web/pending-live-index?book=`` 给的各章待审数（网站 /api/pending-index 原样转发它；12-24 起直读 Worker，很重、无缓存：脉经一次约 55.6 万行，
每本书每次运行只读一次，**这条命令每天最多跑一次，别挂高频定时／CI**，缺省不加 --books 会读全部有开着条目的书，大书多时用 --books 抽小书）。
网站读时现算（落定的格不显示），``pending-settle`` 把落定的开着条目标 resolved——两边应该相等；
中心库比网站多＝落定了没标（跑 ``guji pending-settle --apply``）；网站比中心库多＝条目表里没有、网站却在显示（查 Worker）。
有任何一册不等就退出码 1，可挂 CI／定时。只读，用 GUJI_DATA_TOKEN_READ 之类的只读令牌即可，不打印令牌。
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .volkey import label_key

#: 册／章号归一：取其中的数字、去前导零（``01``／``001``／``vol01`` 同口径，同 Worker normVol）；没有数字原样。
#: 见 `volkey.label_key`。
vol_key = label_key


def compare(db_open: dict[tuple[str, str], int], site: dict[tuple[str, str], int]) -> list[dict]:
    """两边（书, 册）→ 数目；返回不等的行 ``{book, vol, db, site, diff}``（diff＝db−site），按书册排序。"""
    rows = []
    for k in sorted(set(db_open) | set(site)):
        d, s = db_open.get(k, 0), site.get(k, 0)
        if d != s:
            rows.append({"book": k[0], "vol": k[1], "db": d, "site": s, "diff": d - s})
    return rows


def _has_table(conn, name: str) -> bool:
    try:
        conn.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchall()
        return True
    except Exception:  # noqa: BLE001
        return False


def _table_cols(conn, name: str) -> set[str]:
    try:
        return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({name})").fetchall()}
    except Exception:  # noqa: BLE001
        return set()


def db_parity_breakdown(conn, books: list[str] | None = None) -> dict[tuple[str, str], dict[str, int]]:
    """按 (书, 册) 返回三列明细：
    - ``open_total``：中心库 ``state='open'`` 条目总数；
    - ``ai_decided_hidden_by_recheck``：已有确认 ``level='ai'`` 裁定（且无更强人裁/读者票落定）但因 ``recheck=1`` 规则未结案/被隐藏的 open 条目数；
    - ``ai_decided_hidden_by_jiazhu_hold``：已有确认 ``level='ai'`` 裁定（且无更强人裁/读者票落定）但因夹注半格 ``a/b`` AI 暂停闸未结案/被隐藏的 open 条目数。
    最小测试库缺 ``text_decision`` 或相关列时，后两列安全退回 0。"""
    from .review.pending_items import live_table
    tbl = live_table(conn)
    sql = f"SELECT book, vol, count(*) FROM {tbl} WHERE state = 'open'"
    params: list = []
    if books:
        sql += " AND book IN (" + ",".join("?" * len(books)) + ")"
        params = list(books)
    sql += " GROUP BY book, vol"
    out: dict[tuple[str, str], dict[str, int]] = {}
    for book, vol, n in conn.execute(sql, params).fetchall():
        k = (book, vol_key(vol))
        slot = out.setdefault(k, {
            "open_total": 0,
            "ai_decided_hidden_by_recheck": 0,
            "ai_decided_hidden_by_jiazhu_hold": 0,
        })
        slot["open_total"] += int(n)

    cols = _table_cols(conn, tbl)
    needed = {"ws", "book", "vol", "cell", "u", "state", "recheck"}
    if not (needed <= cols and _has_table(conn, "text_decision")):
        return out

    from .ai_hold import is_jiazhu_key, jiazhu_ai_paused, jiazhu_batch_open, recheck_batch_listed, recheck_origin_allowed
    from .review.settle_sync import norm_vol

    paused = jiazhu_ai_paused()
    since_expr = "COALESCE(recheck_since, at)" if {"recheck_since", "at"} <= cols else ("recheck_since" if "recheck_since" in cols else ("at" if "at" in cols else "NULL"))
    has_raw = "raw" in cols
    origin_expr = "json_extract(raw, '$.doc.recheck_origin')" if has_raw else "NULL"

    item_sql = (
        f"SELECT ws, book, vol, cell, u, recheck, {since_expr}, {origin_expr} "
        f"FROM {tbl} WHERE state = 'open' AND u IS NOT NULL AND cell IS NOT NULL"
    )
    item_params: list = []
    if books:
        item_sql += " AND book IN (" + ",".join("?" * len(books)) + ")"
        item_params = list(books)
    items = conn.execute(item_sql, item_params).fetchall()
    if not items:
        return out

    by_ws: dict[str, set[int]] = {}
    for ws, _b, _v, _cell, u, _rc, _since, _orig in items:
        by_ws.setdefault(str(ws), set()).add(int(u))

    dec_by_key: dict[tuple[str, int, str], list[tuple[str, str, str]]] = {}
    for ws, us in by_ws.items():
        u_list = sorted(us)
        for i in range(0, len(u_list), 1500):
            chunk = u_list[i:i + 1500]
            rows = conn.execute(
                "SELECT u, cell_key, level, ts, batch FROM text_decision "
                "WHERE ws = ? AND confirmed = 1 AND unit = 'cell' AND u IN (SELECT value FROM json_each(?))",
                (ws, json.dumps(chunk)),
            ).fetchall()
            for u, ck, lv, ts, batch in rows:
                ck_s = str(ck or "")
                parts = ck_s.split(":", 1)
                if len(parts) != 2:
                    continue
                dec_by_key.setdefault((ws, int(u), f"{norm_vol(parts[0])}:{parts[1]}"), []).append(
                    (str(lv or ""), str(ts or ""), str(batch or ""))
                )

    for ws, book, vol, cell, u, rc, since, origin in items:
        k = (book, vol_key(vol))
        slot = out.get(k)
        if not slot:
            continue
        evs = dec_by_key.get((str(ws), int(u), f"{norm_vol(vol)}:{cell}"), [])
        if not evs:
            continue
        has_human = any(lv in ("human", "reader") for lv, _ts, _b in evs)
        ai_evs = [(ts, batch) for lv, ts, batch in evs if lv == "ai"]
        if not ai_evs or has_human:
            continue
        is_rc = bool(rc)
        is_jz = is_jiazhu_key(cell)
        since_s = str(since or "")
        if is_rc:
            later_ai = [(ts, batch) for ts, batch in ai_evs if not since_s or ts > since_s]
            if not later_ai:
                continue
            rc_pass = any(recheck_batch_listed(b) or recheck_origin_allowed(origin) for _ts, b in later_ai)
            if not rc_pass:
                slot["ai_decided_hidden_by_recheck"] += 1
            elif is_jz and paused and not any(jiazhu_batch_open(b) for _ts, b in later_ai):
                slot["ai_decided_hidden_by_jiazhu_hold"] += 1
        elif is_jz and paused and not any(jiazhu_batch_open(b) for _ts, b in ai_evs):
            slot["ai_decided_hidden_by_jiazhu_hold"] += 1

    return out


def db_open_counts(conn, books: list[str] | None = None) -> dict[tuple[str, str], int]:
    from .review.pending_items import live_table
    sql = f"SELECT book, vol, count(*) FROM {live_table(conn)} WHERE state = 'open'"
    params: list = []
    if books:
        sql += " AND book IN (" + ",".join("?" * len(books)) + ")"
        params = list(books)
    sql += " GROUP BY book, vol"
    out: dict[tuple[str, str], int] = {}
    for book, vol, n in conn.execute(sql, params).fetchall():
        k = (book, vol_key(vol))
        out[k] = out.get(k, 0) + int(n)
    return out


_COUNTS_MEMO: dict[str, dict] = {}     # 书 id → 待审数表；每本书每次运行只读一次（口很重，脉经一次约 55.6 万行）


def worker_counts(book: str, timeout: float = 120) -> dict:
    """Worker `/v1/web/pending-live-index?book=`（12-24 起取代网站 /api/pending-index，网站口原样转发它）：{章: 还剩几格}。
    **很重且无缓存**：同一进程里每本书只读一次（本函数记忆），别放循环、别轮询；跑 pending-parity 每天最多一次。
    网站不认的书 id（HTTP 400）抛 HTTPError(400)，由调用方记 skipped。"""
    if book in _COUNTS_MEMO:
        return _COUNTS_MEMO[book]
    tok = os.environ.get("GUJI_DATA_TOKEN_READ") or os.environ.get("GUJI_DATA_TOKEN") or ""
    if not tok:
        raise SystemExit("缺 GUJI_DATA_TOKEN_READ，读不了 pending-live-index")
    from .datastore.d1conn import query_src
    base = (os.environ.get("GUJI_DATA_URL") or "https://data.open-guji.com").rstrip("/")
    req = urllib.request.Request(f"{base}/v1/web/pending-live-index?" + urllib.parse.urlencode({"book": book}),
                                 headers={"Authorization": "Bearer " + tok, "x-guji-src": query_src(),
                                          "User-Agent": "guji-pending-parity"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        counts = json.load(r).get("counts") or {}
    _COUNTS_MEMO[book] = counts
    return counts


def site_counts(site: str, books: list[str], skipped: list[str] | None = None) -> dict[tuple[str, str], int]:
    """网站各书各册待审数（读 Worker pending-live-index；`site` 参数保留兼容，不再使用）。网站不认的书 id（HTTP 400，如不足 4 位的 ``mai``）
    不算不等，记进 ``skipped``。"""
    out: dict[tuple[str, str], int] = {}
    for b in books:
        try:
            counts = worker_counts(b)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            if skipped is not None:
                skipped.append(b)
            continue
        for vol, n in counts.items():
            if n:
                out[(b, vol_key(vol))] = out.get((b, vol_key(vol)), 0) + int(n)
    return out


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("pending-parity", help="对账：网站待审数＝中心库 open 条目数（不等退出码 1）")
    p.add_argument("--site", default="https://www.openguji.com", help="（已不使用，保留兼容）")
    p.add_argument("--books", default=None, help="只比这些书 id（逗号分隔）；缺省比中心库里有 open 条目的全部书")
    p.add_argument("--json", action="store_true")


def cmd_pending_parity(a) -> int:
    from .datastore.connect import connect
    from . import dbconfig
    dbconfig.apply_env()
    conn = connect()
    books = [x.strip() for x in (a.books or "").split(",") if x.strip()] or None
    breakdown_map = db_parity_breakdown(conn, books)
    db = {k: v["open_total"] for k, v in breakdown_map.items()}
    skipped: list[str] = []
    site = site_counts(a.site, books or sorted({b for b, _ in db}), skipped)
    db = {k: v for k, v in db.items() if k[0] not in skipped}
    breakdown_map = {k: v for k, v in breakdown_map.items() if k[0] not in skipped}
    bad = compare(db, site)
    tot_db, tot_site = sum(db.values()), sum(site.values())
    tot_rc_hidden = sum(v["ai_decided_hidden_by_recheck"] for v in breakdown_map.values())
    tot_jz_hidden = sum(v["ai_decided_hidden_by_jiazhu_hold"] for v in breakdown_map.values())
    breakdown_rows = [
        {
            "book": k[0],
            "vol": k[1],
            "open_total": breakdown_map.get(k, {}).get("open_total", 0),
            "ai_decided_hidden_by_recheck": breakdown_map.get(k, {}).get("ai_decided_hidden_by_recheck", 0),
            "ai_decided_hidden_by_jiazhu_hold": breakdown_map.get(k, {}).get("ai_decided_hidden_by_jiazhu_hold", 0),
            "site": site.get(k, 0),
            "diff": db.get(k, 0) - site.get(k, 0),
        }
        for k in sorted(set(db) | set(site))
    ]
    if a.json:
        print(json.dumps({
            "db_open": tot_db,
            "open_total": tot_db,
            "ai_decided_hidden_by_recheck": tot_rc_hidden,
            "ai_decided_hidden_by_jiazhu_hold": tot_jz_hidden,
            "site": tot_site,
            "skipped_books": skipped,
            "mismatch": bad,
            "breakdown": breakdown_rows,
        }, ensure_ascii=False, indent=1))
    else:
        print(f"中心库 open {tot_db}，网站待审 {tot_site}，不等的（书,册）{len(bad)} 个")
        print(
            f"三列明细：open_total={tot_db}，"
            f"ai_decided_hidden_by_recheck={tot_rc_hidden}，"
            f"ai_decided_hidden_by_jiazhu_hold={tot_jz_hidden}"
        )
        if skipped:
            print(f"网站不认的书 id（没比）：{'、'.join(skipped)}")
        for r in bad[:40]:
            bm = breakdown_map.get((r["book"], r["vol"]), {})
            extra = ""
            if bm.get("ai_decided_hidden_by_recheck") or bm.get("ai_decided_hidden_by_jiazhu_hold"):
                extra = (
                    f" [recheck_ai_hidden={bm.get('ai_decided_hidden_by_recheck', 0)},"
                    f" jiazhu_hold_hidden={bm.get('ai_decided_hidden_by_jiazhu_hold', 0)}]"
                )
            print(f"  {r['book']} 册{r['vol']}：中心库 {r['db']}／网站 {r['site']}（{r['diff']:+d}）{extra}")
        if any(r["diff"] > 0 for r in bad):
            print("中心库比网站多：落定了没标，跑 guji pending-settle --apply --sync")
        if any(r["diff"] < 0 for r in bad):
            print("网站比中心库多：条目表里没有、网站却在显示，查 Worker")
    return 1 if bad else 0


COMMANDS = {"pending-parity": (add_parser, cmd_pending_parity)}
