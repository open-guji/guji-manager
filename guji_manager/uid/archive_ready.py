"""``guji uid archive-ready``：哪些册的字格身份账满足「整理完」五条（Sheldon 12-15 点头）。**只报，不归档、不删。**

五条（方案文档 web/uid身份账长期方案.md 8.4）：
1. book-text 定稿冻结：进度表 ``stage=released`` 且有 ``frozen_version``；
2. 没有待办挂在格号上：``pending_review=0``，且没有 ``confirmed=1 AND consumed=0`` 的单字决定；
3. book-text 与账对得上：book-text 每格 ``u`` 的集合＝账现行 u 的集合，``u_max``、``u_retired`` 一致（归档前现核，只对前两条已过的册做）；
4. 没有在途的重切／换包任务：任务库里这册没有 queued／running／blocked 的单；
5. 静置期：账最后一次写入（``ts``）距今 ≥ 30 天（``--days`` 可改）。

读量：账的最晚时间按工作区一条分组查（走 (ws, book, ts) 索引）；进度表按工作区一条；单字决定每册一条（走部分索引）；
账本身（几百行到几千行）只对前几条都过了的册才读，一册一条查询。
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUIET_DAYS = 30
OPEN_JOB_STATUS = ["queued", "running", "blocked"]


def _parse_ts(s: str) -> datetime | None:
    try:
        d = datetime.fromisoformat((s or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def check_book_text(led, bt) -> list[str]:
    """第 3 条：book-text（``BookTextState``）与账现行状态对得上。返回差异（空＝对得上）。"""
    errs: list[str] = []
    bt_u = {u for cs in bt.cells.values() for u, _, _ in cs}
    led_u = set(led.current().values())
    if bt_u != led_u:
        errs.append(f"u 集合不同：只在 book-text {sorted(bt_u - led_u)[:5]}（共 {len(bt_u - led_u)}），"
                    f"只在账 {sorted(led_u - bt_u)[:5]}（共 {len(led_u - bt_u)}）")
    if bt.u_max != led.u_max():
        errs.append(f"u_max：book-text {bt.u_max}，账 {led.u_max()}")
    led_ret = set(led.retired())
    if bt.retired != led_ret:
        errs.append(f"u_retired 不同：只在 book-text {sorted(bt.retired - led_ret)[:5]}，只在账 {sorted(led_ret - bt.retired)[:5]}")
    return errs


def _ledger_from_db(conn, ws: str, book: str):
    from .ledger import Ledger
    cur = conn.cursor()
    cur.execute("SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ? ORDER BY src_line", (ws, f"feedback/uid/{book}.jsonl"))
    d = Path(tempfile.mkdtemp())
    (d / f"{book}.jsonl").write_text("".join(r[0] + "\n" for r in cur.fetchall()), encoding="utf-8")
    return Ledger.load(book, d)


def run(*, days: int = QUIET_DAYS, ws_only: str | None = None, say=print, now: datetime | None = None,
        load_book_text=None, open_jobs=None) -> dict:
    from ..datastore import d1conn
    from . import audit, booktext
    now = now or datetime.now(timezone.utc)
    load_book_text = load_book_text or booktext.load
    conn = d1conn.connect()
    cur = conn.cursor()
    cur.execute("SELECT ws FROM workspaces w WHERE EXISTS (SELECT 1 FROM uid_ledger e WHERE e.ws = w.ws)")
    from ..datastore import archived, gitmode          # git 模式的书账在书仓（12-31）：本机带着它的书仓才看
    wss = gitmode.audit_scope([r[0] for r in cur.fetchall()], archived.git_books(conn), say)
    wss = [w for w in wss if not ws_only or w == ws_only]
    if open_jobs is None:
        open_jobs = _open_jobs_fn()
    out: list[dict] = []
    for ws in wss:
        last = audit.ledger_state(conn, ws)
        bid = audit.book_id_of(ws)
        cur.execute("SELECT vol, cv_book, stage, frozen_version, pending_review FROM progress_volume WHERE ws = ?", (ws,))
        pv = {}
        for vol, cvb, stage, frozen, pend in cur.fetchall():
            pv[str(cvb or vol)] = (stage, frozen, pend)
            pv.setdefault(str(vol), (stage, frozen, pend))
        for book in sorted(last):
            r = {"ws": ws, "book": book, "ready": False, "fail": []}
            stage, frozen, pend = pv.get(book, (None, None, None))
            # 1
            if not (stage == "released" and frozen):
                r["fail"].append(f"1 未冻结（stage={stage or '进度表无此册'}，frozen_version={frozen or '无'}）")
            # 5
            t = _parse_ts(last[book])
            if t is None or now - t < timedelta(days=days):
                r["fail"].append(f"5 静置不足 {days} 天（最后写入 {last[book] or '无'}）")
            r["last_write"] = last[book]
            if r["fail"]:                                   # 便宜的先筛，不读账、不查别的
                out.append(r)
                continue
            # 2
            if pend not in (0, "0"):
                r["fail"].append(f"2 待审 {pend}")
            from ..volkey import spellings          # 册名写法不一（01／001）的旧行也算这册（12-28）
            _bk = spellings(book)
            cur.execute(f"SELECT count(*) FROM text_decision WHERE ws = ? AND book IN ({','.join('?' * len(_bk))}) AND confirmed = 1 AND consumed = 0", (ws, *_bk))
            n_open = cur.fetchone()[0]
            if n_open:
                r["fail"].append(f"2 已确认未落地的单字决定 {n_open} 条")
            # 4
            jobs = open_jobs(bid, book) if bid else None
            if jobs is None:
                r["fail"].append("4 查不到任务库（不能判定）")
            elif jobs:
                r["fail"].append(f"4 有未完任务 {jobs[:3]}")
            if r["fail"]:
                out.append(r)
                continue
            # 3
            bt = load_book_text(book, ws)
            if bt is None:
                r["fail"].append("3 找不到 book-text（不能判定）")
            else:
                led = _ledger_from_db(conn, ws, book)
                r["fail"] += [f"3 {e}" for e in check_book_text(led, bt)]
            r["ready"] = not r["fail"]
            out.append(r)
    ready = [r for r in out if r["ready"]]
    for r in ready:
        say(f"可归档：{r['ws']}/{r['book']}（最后写入 {r['last_write']}）")
    say(f"字格身份账「整理完」自检：{len(out)} 册有账，满足五条 {len(ready)} 册（只报告，未归档）")
    return {"books": len(out), "ready": [f"{r['ws']}/{r['book']}" for r in ready],
            "not_ready": {f"{r['ws']}/{r['book']}": r["fail"] for r in out if not r["ready"]}}


def _open_jobs_fn():
    from ..jobs import store as S
    try:
        conn = S.connect()
    except (Exception, SystemExit):  # noqa: BLE001 —— 没有任务库令牌时 connect 会 SystemExit
        return lambda bid, book: None

    def f(bid: str, book: str):
        try:
            rows = S.list_jobs(conn, status=OPEN_JOB_STATUS, book=book, book_id=bid, limit=20)
        except Exception:  # noqa: BLE001
            return None
        return [f"#{r['id']} {r.get('kind') or ''} {r['status']}" for r in rows]
    return f


def cmd(a) -> None:
    r = run(days=a.days, ws_only=a.ws)
    print(json.dumps(r, ensure_ascii=False, indent=1))
