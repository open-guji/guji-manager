"""任务库读写的 D1 写法（与 store.py 的 Postgres 写法一一对应，由 store 按连接类型分派）。

D1 没有交互式事务、没有 ``SELECT … FOR UPDATE``。这里每个操作都是**一次请求、一批语句**（Worker 一批一个事务，
D1 单库串行执行，天然不会两人同时领到一条）：
- 「刚改的那几行」靠本次随机标记 ``mark`` 找，后面的语句 ``WHERE mark = ?`` 接着写事件、开 attempt；
- 有条件的分支写成 ``UPDATE … WHERE <条件> RETURNING``，回来的行就是分支走了哪条；
- 时间用库里的 ``strftime('now')``，随机退避在客户端算好传进去。
领单、收回、收尾的查询都走部分索引（排队的、在跑的、没收尾的），不扫全表：D1 按读的行数计费。
"""
from __future__ import annotations
from guji_manager import resources as _res

import json
import os
import random
import re
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone

from .d1 import NOW

TERMINAL = ("succeeded", "failed", "blocked", "cancelled")
_TERM_SQL = "('succeeded', 'failed', 'blocked', 'cancelled')"


def _tag() -> str:
    return uuid.uuid4().hex


def _plus(minutes_param: str = "?") -> str:
    """now + N 分钟（N 是参数）。"""
    return f"strftime('%Y-%m-%dT%H:%M:%fZ','now','+' || {minutes_param} || ' minutes')"


def _secs_plus(param: str = "?") -> str:
    return f"strftime('%Y-%m-%dT%H:%M:%fZ','now','+' || {param} || ' seconds')"


def _ev(job_expr: str, att_expr: str, stage: str, level: str, msg_expr: str, from_where: str) -> str:
    return (f"INSERT INTO event (job_id, attempt_id, stage, level, msg) SELECT {job_expr}, {att_expr}, '{stage}', "
            f"'{level}', {msg_expr} {from_where}")


def init(conn) -> None:
    from importlib import resources
    text = resources.files(__package__).joinpath("schema_d1.sql").read_text(encoding="utf-8")
    stmts = [s.strip() for s in text.split(";\n") if s.strip() and not s.strip().startswith("--")]
    conn.batch([(s, []) for s in stmts])
    machine_add_ml_columns(conn)


#: 心跳可选字段（SCADA 12-20）：老库 machine 表没有这两列，init 补；没补之前心跳不写它们（不报错）
_MACHINE_OPT_COLS = ("sklearn_ver", "ml_deps")


def machine_add_ml_columns(conn) -> list[str]:
    """machine 表缺 sklearn_ver／ml_deps 就 ALTER ADD COLUMN（幂等）；表还没建就不动。返回新加的列。生产表：只由 init 调，init 须用户点头。"""
    if not conn.q("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'machine'"):
        return []
    have = {r["name"] for r in conn.q("SELECT name FROM pragma_table_info('machine')")}
    add = [c for c in _MACHINE_OPT_COLS if c not in have]
    for c in add:
        conn.batch([(f"ALTER TABLE machine ADD COLUMN {c} TEXT", [])])
    _OPT_COLS_OK.clear()
    return add


_OPT_COLS_OK: dict[int, tuple[bool, float]] = {}
_OPT_COLS_RECHECK_S = 120      # 没有列时隔这么久再查一次（常驻执行方进程里，列后来才补上要能自己发现，12-20 补列后心跳没写的教训）


def _has_opt_cols(conn) -> bool:
    import time
    k = id(conn)
    hit = _OPT_COLS_OK.get(k)
    if hit is None or (not hit[0] and time.time() - hit[1] > _OPT_COLS_RECHECK_S):
        have = {r["name"] for r in conn.q("SELECT name FROM pragma_table_info('machine')")}
        hit = _OPT_COLS_OK[k] = (all(c in have for c in _MACHINE_OPT_COLS), time.time())
    return hit[0]


def _now(conn):
    return conn.q(f"SELECT {NOW} AS at")[0]["at"]


# ── 提交与查看 ────────────────────────────────────────────────────────────

def submit(conn, spec: dict, h: str, *, by: str, why: str | None, priority: int = 100,
           depends_on: list[int] | None = None, again: bool = False, book_id: str | None = None) -> dict:
    t = _tag()
    dup = ("(SELECT id FROM job WHERE spec_hash = ?1 AND status IN ('queued','running','succeeded')"
           " ORDER BY (status = 'succeeded') DESC, id DESC LIMIT 1)")
    no_dup = 1 if again else 0
    res = conn.batch([
        (f"INSERT INTO job (kind, book, book_id, spec, spec_hash, status, priority, depends_on, duplicate_of,"
         f" submitted_by, why, finished_at, mark)"
         f" SELECT ?2, ?3, ?4, ?5, ?1, CASE WHEN d IS NULL THEN 'queued' ELSE 'duplicate' END, ?6, ?7, d, ?8, ?9,"
         f" CASE WHEN d IS NULL THEN NULL ELSE {NOW} END, ?10"
         f" FROM (SELECT CASE WHEN ?11 THEN NULL ELSE {dup} END AS d) RETURNING *",
         [h, spec["kind"], spec["book"], book_id, json.dumps(spec, ensure_ascii=False), priority,
          json.dumps(depends_on or []), by, why, t, no_dup]),
        (_ev("j.id", "NULL", "submit", "info",
             "?2 || ' 提交' || CASE WHEN j.duplicate_of IS NULL THEN '' ELSE '；与 #' || j.duplicate_of || '（' || "
             "d.status || '）同一配置，不另跑' END",
             "FROM job j LEFT JOIN job d ON d.id = j.duplicate_of WHERE j.mark = ?1"), [t, by]),
        ("SELECT d.status FROM job j JOIN job d ON d.id = j.duplicate_of WHERE j.mark = ?1", [t]),
    ])
    row = res[0][0]
    row["dup_status"] = res[2][0]["status"] if res[2] else None
    row["superseded"] = 0 if row.get("status") != "queued" else supersede_blocked(conn, row["id"], spec, by, book_id)
    return row


def _step_idx(name) -> int:
    from ..recompute.triggers import DEFAULT_ORDER
    try:
        return DEFAULT_ORDER.index(str(name))
    except ValueError:
        return -1


def _page_set(p):
    """页范围 → 页号集合；all／auto:… 等认不全的返回 None。"""
    p = str(p or "all").strip()
    if p == "all":
        return "all"
    if p.startswith("auto") or not re.fullmatch(r"[\d,\s-]+", p):
        return None
    out: set[int] = set()
    for part in p.replace(" ", "").split(","):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        out |= set(range(int(lo), int(hi or lo) + 1))
    return out


def _covers(new_pages, old_pages) -> bool:
    n, o = _page_set(new_pages), _page_set(old_pages)
    if n == "all":
        return True
    if n is None or o is None or o == "all":
        return str(new_pages) == str(old_pages)
    return o <= n


def supersede_blocked(conn, new_id: int, spec: dict, by: str, book_id: str | None) -> int:
    """12-23：新单排上后，同册（book＋book_id）、同 kind 的旧「拦下」单自动标「已被新单取代」，免得拦下的旧单越攒越多
    （11 月起攒了 84 张）。条件：新单起步不晚于旧单、页范围覆盖旧单——被 basecheck 拦下的单重交时起步必然改早，
    所以不要求同一起步；只重跑部分页的新单不取代整册旧单。只取代 blocked，不碰排队／在跑／失败的单。返回取代了几张。"""
    new_from = (spec.get("steps") or {}).get("from")
    ni = _step_idx(new_from)
    if ni < 0 or spec.get("book") is None:
        return 0
    rows = conn.batch([("SELECT id, spec FROM job WHERE status = 'blocked' AND kind = ?1 AND book = ?2"
                        " AND coalesce(book_id, '') = coalesce(?3, '') AND id < ?4 LIMIT 50",
                        [spec["kind"], spec["book"], book_id, new_id])])[0]
    ids = []
    for r in rows:
        try:
            osp = json.loads(r["spec"]) if isinstance(r["spec"], str) else (r["spec"] or {})
        except ValueError:
            continue
        oi = _step_idx((osp.get("steps") or {}).get("from"))
        if oi < 0 or ni > oi or not _covers(spec.get("pages"), osp.get("pages")):
            continue
        ids.append(r["id"])
    n = 0
    for jid in ids:
        t = _tag()
        res = conn.batch([
            (f"UPDATE job SET status = 'cancelled', finished_at = {NOW}, updated_at = {NOW}, mark = ?2"
             " WHERE id = ?1 AND status = 'blocked' RETURNING id", [jid, t]),
            (_ev("id", "NULL", "cancel", "info", "'已被新单 #' || ?2 || ' 取代（同册同类、起步不晚于它、页范围覆盖它；' || ?3 || ' 重交）'",
                 "FROM job WHERE mark = ?1"), [t, new_id, by]),
        ])
        n += 1 if res[0] else 0
    return n


def merge_pages(conn, job_id: int, old_hash: str, spec: dict, new_hash: str, by: str, msg: str) -> bool:
    """把还在排队、没领过的单改成多页（合并零碎单页重跑，jobs/merge_pages.py）。条件写死在 WHERE：
    仍是 queued、没领过、指纹还是读到时那个——被领走或被别人改了就不动，返回 False。"""
    t = _tag()
    res = conn.batch([
        (f"UPDATE job SET spec = ?2, spec_hash = ?3, updated_at = {NOW}, mark = ?5"
         " WHERE id = ?1 AND status = 'queued' AND attempts = 0 AND spec_hash = ?4 RETURNING id",
         [job_id, json.dumps(spec, ensure_ascii=False), new_hash, old_hash, t]),
        (_ev("id", "NULL", "merge", "info", "?2", "FROM job WHERE mark = ?1"), [t, msg]),
    ])
    return bool(res[0])


def list_jobs(conn, *, status=None, book=None, limit=30, mine=None, book_id=None) -> list[dict]:
    """列任务：在跑的在前、排队的（按优先级、号）次之、其余按号倒序，至多 limit 条。

    12-22 任务库 D1 CPU 超限（CV0：这条每次读约 5.9 万行、3–6 秒）：原写法 ORDER BY 里用 (status='running') 等表达式，
    要把全表（含每行的大 spec）读出来排序，j.* 和相关子查询也跟着对全表算。改成：先按三段各取至多 limit 个号（只碰
    status／priority 索引或主键倒序，不读 spec），合并取前 limit 个，再按号取整行。顺序与原来一致。"""
    flt, a = [], []
    if status:
        flt.append("AND j.status IN (SELECT value FROM json_each(?))")
        a.append(json.dumps(list(status)))
    if book:
        flt.append("AND j.book = ?")
        a.append(book)
    if book_id:
        flt.append("AND j.book_id = ?")
        a.append(book_id)
    if mine:
        flt.append("AND j.submitted_by = ?")
        a.append(mine)
    f = " ".join(flt)
    seg = lambda cond, g, k, ordr: (   # noqa: E731
        f"SELECT * FROM (SELECT j.id AS id, {g} AS g, {k} AS k FROM job j WHERE {cond} {f} ORDER BY {ordr} LIMIT ?)")
    ids_sql = (" UNION ALL ".join([
        seg("j.status = 'running'", 0, "-j.id", "j.id DESC"),
        seg("j.status = 'queued'", 1, "j.priority * 1000000000 + j.id", "j.priority, j.id"),
        seg("j.status NOT IN ('running', 'queued')", 2, "-j.id", "j.id DESC"),
    ]) + " ORDER BY g, k LIMIT ?")
    # 参数顺序：三段各一份过滤参数加自己的 limit，最后总 limit
    args = []
    for _ in range(3):
        args += a + [limit]
    args.append(limit)
    ids = [r["id"] for r in conn.q(ids_sql, args)]
    if not ids:
        return []
    rows = conn.q("SELECT j.*, (SELECT a.worker FROM attempt a WHERE a.job_id = j.id ORDER BY a.n DESC LIMIT 1) AS worker"
                  " FROM job j WHERE j.id IN (SELECT value FROM json_each(?))", [json.dumps(ids)])
    by = {r["id"]: r for r in rows}
    return [by[i] for i in ids if i in by]


def get(conn, job_id: int) -> dict | None:
    r = conn.q("SELECT * FROM job WHERE id = ?", [job_id])
    return r[0] if r else None


def detail(conn, job_id: int) -> dict | None:
    j = get(conn, job_id)
    if j is None:
        return None
    j["attempts_rows"] = conn.q("SELECT * FROM attempt WHERE job_id = ? ORDER BY n", [job_id])
    j["events"] = conn.q("SELECT * FROM event WHERE job_id = ? ORDER BY id", [job_id])
    j["results"] = conn.q("SELECT * FROM result WHERE job_id = ? ORDER BY id", [job_id])
    return j


def results(conn, job_id: int, kind: str | None = None) -> list[dict]:
    if kind:
        return conn.q("SELECT * FROM result WHERE job_id = ? AND kind = ? ORDER BY id", [job_id, kind])
    return conn.q("SELECT * FROM result WHERE job_id = ? ORDER BY id", [job_id])


def cancel(conn, job_id: int, by: str) -> str:
    t = _tag()
    res = conn.batch([
        (f"UPDATE job SET status = 'cancelled', finished_at = {NOW}, updated_at = {NOW}, mark = ?2"
         " WHERE id = ?1 AND status IN ('queued', 'blocked') RETURNING id", [job_id, t]),
        (f"UPDATE job SET cancel_requested = 1, updated_at = {NOW}, mark = ?2"
         " WHERE id = ?1 AND status = 'running' RETURNING id", [job_id, t]),
        (_ev("id", "NULL", "cancel", "info",
             "?2 || CASE WHEN status = 'cancelled' THEN ' 取消（还没开跑）' ELSE ' 要求停下' END",
             "FROM job WHERE mark = ?1"), [t, by]),
        ("SELECT status FROM job WHERE id = ?1", [job_id]),
    ])
    if res[0]:
        return "已取消"
    if res[1]:
        return "已要求停下（执行方一分钟内停）"
    if not res[3]:
        return "没有这条"
    return f"已是 {res[3][0]['status']}，不用取消"


def bump(conn, job_id: int, priority: int, by: str) -> bool:
    t = _tag()
    res = conn.batch([
        (f"UPDATE job SET priority = ?2, updated_at = {NOW}, mark = ?3 WHERE id = ?1 AND status = 'queued' RETURNING id",
         [job_id, priority, t]),
        (_ev("id", "NULL", "bump", "info", "?2 || ' 把优先级改成 ' || ?3 || '（越小越先）'", "FROM job WHERE mark = ?1"),
         [t, by, priority]),
    ])
    return bool(res[0])


def set_manager_min(conn, job_id: int, ver: str, n: int, by: str) -> bool:
    """改还在排队的单的最低 manager 版本（spec.manager_min／manager_min_n；它们不进 spec_hash，指纹不变）。
    12-22 康熙 03 #30900：修复在 0.8.100，旧版执行机领到又退回。已被领走（不是 queued）的不动。"""
    t = _tag()
    res = conn.batch([
        ("UPDATE job SET spec = json_set(spec, '$.manager_min', ?2, '$.manager_min_n', ?3), updated_at = " + NOW + ", mark = ?4"
         " WHERE id = ?1 AND status = 'queued' RETURNING id", [job_id, ver, n, t]),
        (_ev("id", "NULL", "set-min", "info", "?2 || ' 把最低 manager 版本改成 ' || ?3", "FROM job WHERE mark = ?1"), [t, by, ver]),
    ])
    return bool(res[0])


def retry(conn, job_id: int, by: str) -> bool:
    t = _tag()
    res = conn.batch([
        ("UPDATE job SET status = 'queued', attempts = 0, error = NULL, stage = NULL, progress = NULL,"
         f" cancel_requested = 0, finished_at = NULL, run_after = NULL, updated_at = {NOW}, mark = ?2"
         " WHERE id = ?1 AND status IN ('failed','blocked','cancelled') RETURNING id", [job_id, t]),
        (_ev("id", "NULL", "retry", "info", "?2 || ' 重新排队'", "FROM job WHERE mark = ?1"), [t, by]),
    ])
    return bool(res[0])


# ── 执行方 ────────────────────────────────────────────────────────────────

#: 同一次收回里过期的领单数达到这个数，多半是任务库卡了（心跳写不进去），不是机器同时死：再缓这么多秒收。MASS_REAP_N=0 关
#: 失联一次的单转只派单（优先级 1000）；设 GUJI_JOBS_LOST_TO_DISPATCH=0 关
LOST_TO_DISPATCH = os.environ.get("GUJI_JOBS_LOST_TO_DISPATCH", "1") != "0"
#: 失联满这么多次就停下报人（12-22 数据回放：失联满 8 次的 161 张单只有 49% 最后跑成，3 次的 82% 会跑成，所以不早停，只在 8 次收口）；0＝不设
LOST_STOP_N = int(os.environ.get("GUJI_JOBS_LOST_STOP_N") or 8)
MASS_REAP_N = int(os.environ.get("GUJI_JOBS_MASS_REAP_N") or 5) or 10**9
MASS_REAP_GRACE_S = int(os.environ.get("GUJI_JOBS_MASS_REAP_GRACE_S") or 180)


def _reap_stmts(t: str, free: int) -> list[tuple[str, list]]:
    """收回过期领单＋依赖失败拦下，一批语句（单独调或并进领单那一批）。"""
    lost_n = "(SELECT count(*) FROM attempt l WHERE l.job_id = job.id AND l.outcome = 'lost')"
    exhausted = (f"(attempts - min(max({lost_n}, 0), ?2) >= max_attempts"
                 + (f" OR {lost_n} >= {int(LOST_STOP_N)}" if LOST_STOP_N > 0 else "") + ")")
    return [
        # 失联原因（阶段、最后心跳、静默秒数、派单还是自领）写进 attempt.log_tail 的 JSON {"lost": {...}}，不加列（CV0 12-22）。
        # 大批同时过期（≥ MASS_REAP_N 条）多半是任务库自己卡了、心跳写不进去，不是这么多机器同时死：缓 MASS_REAP_GRACE_S 秒
        # 再收，期间机器的心跳续上就不会被判失联（12-22 03:19 大查询那几分钟，#30334 在好端端的机器上被收回）
        (f"UPDATE attempt SET finished_at = {NOW}, outcome = 'lost', mark = ?1,"
         " log_tail = json_object('lost', json_object('code', 'LEASE_LOST',"
         "   'stage', (SELECT j.stage FROM job j WHERE j.id = attempt.job_id),"
         "   'progress', substr((SELECT j.progress FROM job j WHERE j.id = attempt.job_id), 1, 160),"
         "   'last_heartbeat', heartbeat_at,"
         "   'silent_s', CAST(round((julianday('now') - julianday(heartbeat_at)) * 86400) AS INTEGER),"
         "   'ran_s', CAST(round((julianday(heartbeat_at) - julianday(started_at)) * 86400) AS INTEGER),"
         "   'worker', worker, 'session', session,"
         "   'mode', CASE WHEN (SELECT j.priority FROM job j WHERE j.id = attempt.job_id) >= 1000 THEN 'dispatch' ELSE 'self' END,"
         "   'turn_ended', 'unknown'))"
         f" WHERE finished_at IS NULL AND lease_until < strftime('%Y-%m-%dT%H:%M:%fZ','now',"
         f" CASE WHEN (SELECT count(*) FROM attempt x WHERE x.finished_at IS NULL AND x.lease_until < {NOW}) >= {MASS_REAP_N}"
         f" THEN '-{MASS_REAP_GRACE_S} seconds' ELSE '+0 seconds' END)"
         " RETURNING id, job_id, worker", [t]),
        # 已有人要求停下（cancel_requested）的单失联：记 cancelled，不退回排队（11-26 全唐文撤单后又被领走）
        (f"UPDATE job SET status = CASE WHEN cancel_requested THEN 'cancelled' WHEN {exhausted} THEN 'failed' ELSE 'queued' END,"
         # 失联一次的单转「只派单」（优先级 1000）：自领会话（cc-C）跑 8 分钟以上的长单必丢（12-22 一小时丢约 47 次、cc-B 派单 0 次）
         f" priority = CASE WHEN ?3 = 1 AND NOT cancel_requested AND NOT {exhausted} AND priority < 1000 THEN 1000 ELSE priority END,"
         f" finished_at = CASE WHEN cancel_requested OR {exhausted} THEN {NOW} ELSE finished_at END,"
         f" error = CASE WHEN cancel_requested THEN '有人要求停下（执行会话失联，租约过期后记取消）'"
         f" WHEN {exhausted} THEN '执行会话失联 ' || attempts || ' 次（租约过期）' ELSE error END,"
         f" stage = CASE WHEN cancel_requested OR {exhausted} THEN stage ELSE NULL END, updated_at = {NOW}, mark = ?1"
         " WHERE status = 'running' AND id IN (SELECT job_id FROM attempt WHERE mark = ?1)"
         " RETURNING id, status", [t, free, 1 if LOST_TO_DISPATCH else 0]),
        (_ev("a.job_id", "a.id", "reap", "warn",
             "a.worker || CASE WHEN j.status = 'queued' THEN ' 失联，租约过期，退回排队'"
             " WHEN j.status = 'cancelled' THEN ' 失联，已有人要求停下，记取消' ELSE ' 失联，次数用完' END"
             " || '（' || CASE json_extract(a.log_tail, '$.lost.mode') WHEN 'dispatch' THEN '派单' ELSE '自领' END"
             " || '，阶段 ' || coalesce(json_extract(a.log_tail, '$.lost.stage'), '？')"
             " || '，跑了 ' || coalesce(json_extract(a.log_tail, '$.lost.ran_s'), '？') || ' 秒后没了心跳）'",
             "FROM attempt a JOIN job j ON j.id = a.job_id AND j.mark = ?1 WHERE a.mark = ?1"), [t]),
        (f"UPDATE job SET status = 'blocked', finished_at = {NOW}, updated_at = {NOW}, mark = ?1,"
         " error = (SELECT '依赖 ' || group_concat('#' || d.id || '（' || d.status || '）', '、') || ' 没成功，不跑'"
         "          FROM job d WHERE d.id IN (SELECT value FROM json_each(job.depends_on))"
         "          AND d.status IN ('failed','blocked','cancelled'))"
         " WHERE status = 'queued' AND depends_on <> '[]' AND EXISTS (SELECT 1 FROM job d"
         "   WHERE d.id IN (SELECT value FROM json_each(job.depends_on)) AND d.status IN ('failed','blocked','cancelled'))"
         " RETURNING id", [t]),
        (_ev("id", "NULL", "reap", "warn", "'依赖的任务没成功，不跑'", "FROM job WHERE mark = ?1 AND status = 'blocked'"),
         [t]),
        # 收回过期领单的同时，把那台执行方（还显示 busy、挂着已收回单的）置 stopped、清 job_id；没有进行中领单、24 小时没报到的僵尸行一并清
        # （SCADA 12-21：63 行 >24h 无租约的 worker 行手工置 stopped；它们醒来再报到时 worker_seen 会改回 idle/busy，不会误杀活机）。
        # 必须放在最后：claim 批按 len(stmts) 取偏移，reap 返回值读的是 0..4 号
        ("UPDATE worker SET state = 'stopped', job_id = NULL,"
         " note = coalesce(note, '') || CASE WHEN note IS NULL OR note = '' THEN '' ELSE '；' END || '租约过期收回，自动置 stopped'"
         " WHERE state <> 'stopped'"
         " AND NOT EXISTS (SELECT 1 FROM attempt x WHERE x.worker = worker.name AND x.finished_at IS NULL)"
         " AND (name IN (SELECT worker FROM attempt WHERE mark = ?1)"
         f"      OR seen_at < strftime('%Y-%m-%dT%H:%M:%fZ','now','-24 hours')) RETURNING name", [t]),
    ]


def reap(conn, *, free: int | None = None) -> list[tuple[int, str]]:
    from .store import LOST_FREE
    res = conn.batch(_reap_stmts(_tag(), LOST_FREE if free is None else free))
    return [(r["id"], r["status"]) for r in res[1]] + [(r["id"], "blocked") for r in res[3]]



def reclaim_own(conn, worker: str, *, session: str | None = None, free: int | None = None) -> list[tuple[int, str]]:
    """执行方上线时收回**自己**上一个进程没收尾的领单，不等租约过期（12-08 全唐文 72 小时失联 65 次，
    每次白等租约约 10 分钟、共约 11 小时）。拿到本机锁说明同机旧进程已死；只认同名且同会话（会话缺省时同名）。"""
    from .store import LOST_FREE
    t = _tag()
    expire = ("UPDATE attempt SET lease_until = strftime('%Y-%m-%dT%H:%M:%fZ','now','-1 seconds')"
              " WHERE finished_at IS NULL AND worker = ?1 AND (?2 IS NULL OR session = ?2)"
              " RETURNING id", [worker, session])
    res = conn.batch([expire] + _reap_stmts(t, LOST_FREE if free is None else free))
    return own_reaped(res, worker)


def own_reaped(res: list, worker: str) -> list[tuple[int, str]]:
    """reclaim_own 那批的返回里只留**本执行方自己**的单。收回语句顺带把全库所有过期租约一起收了（别家冻结醒来前被收的也在内），
    res[1] 是被收的领单（id, job_id, worker），res[2] 是对应的单（id, status）；以前整个 res[2] 都报成「本执行方上个进程的」，
    12-22 cc-B-13 上线时把 srv-gcp-1 的 #30328 报成自己的（日志误导，库里没误收：那条租约确实过期了）。"""
    mine = {r["job_id"] for r in res[1] if r.get("worker") == worker}
    return [(r["id"], r["status"]) for r in res[2] if r["id"] in mine]

#: 重型整册单（含 row_segment／glyph_match 步）只派 w2 池（Book/协调者 12-08：12-05 起旧 worker-N 池失联 189/成功 25，w2 失联 16/成功 373）。
#: 判定：rerun／ab 单的 steps 区间 [from, to] 含 row_segment 或 glyph_match（12-08 全唐文 glyph_match→尾 的单在旧池失联 30／成功 8，row_segment 一条没有，原判定漏了）；from 缺＝从头、to 缺＝到尾。执行方名字以该前缀开头才领这类单，
#: （12-27 起领单不再分轻重，前缀环境变量 GUJI_JOBS_HEAVY_POOL 已删：旧变量设着就报错。）
#: 12-08 Book 第 7 轮：近 24h 旧池失联率 bench 3/7、roundcheck 2/6（w2 为 1/8、0/4），bench／roundcheck 单整单算重型，同样只派 w2 池。
HEAVY_STEPS = ("row_segment", "glyph_match")


def _heavy_cond() -> str:
    """区间含某个重型步：from 缺＝从头（含）、from ≤ 该步；to 缺＝到尾、to ≥ 该步。每个重型步占两个参数（?10+2i, ?11+2i）。"""
    parts = []
    for i in range(len(HEAVY_STEPS)):
        f, t = 10 + 2 * i, 11 + 2 * i
        parts.append(f"((json_extract(j.spec, '$.steps.from') IS NULL OR json_extract(j.spec, '$.steps.from') IN"
                     f" (SELECT value FROM json_each(?{f}))) AND (json_extract(j.spec, '$.steps.to') IS NULL OR"
                     f" json_extract(j.spec, '$.steps.to') NOT IN (SELECT value FROM json_each(?{t}))))")
    return " OR ".join(parts)


#: 机器注册表（machine）里重型单的分配：pool＝heavy 一律领；pool＝auto 且 caps 含 heavy 且 provider 在此列才领。
MACHINE_HEAVY_PROVIDERS = ("gcp", "home")
MACHINE_POOLS = ("auto", "heavy", "light", "none")
_MACHINE_TABLE = {"ok": False, "no_until": 0.0}   # 表在不在：在了就一直在，不在 5 分钟内不再问


class MachineTableMissing(Exception):
    """任务库还没建 machine 表（先 guji_jobs init）。"""


def machine_table_exists(conn, *, fresh: bool = False) -> bool:
    """machine 表在不在。查 sqlite_master（读不会报错），不去撞「no such table」：
    D1 Worker 对 SQL 错误回 5xx，客户端会重试几十秒（12-09 w2-2 上 machine ls 挂 90 秒不返回）。"""
    import time
    if _MACHINE_TABLE["ok"]:
        return True
    if not fresh and time.time() < _MACHINE_TABLE["no_until"]:
        return False
    ok = bool(conn.q("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'machine'"))
    if ok:
        _MACHINE_TABLE["ok"] = True
    else:
        _MACHINE_TABLE["no_until"] = time.time() + 300
    return ok


def _need_machine_table(conn) -> None:
    if not machine_table_exists(conn, fresh=True):
        raise MachineTableMissing("machine 表还没建：先执行 guji_jobs init（幂等，只新增 machine 表）")


def machine_policy(conn, worker: str) -> dict | None:
    """执行方在 machine 表里的分配设定；没登记、或表还没建（新版先发、表后建）就 None（退回前缀规则）。"""
    if not machine_table_exists(conn):
        return None
    rows = conn.q("SELECT pool, enabled, provider, caps FROM machine WHERE id = ?", [worker])
    return rows[0] if rows else None


def machine_heavy(pol: dict | None, worker: str) -> bool:
    """所有在线机器都能领任何单（12-16 Sheldon 定：以后不分轻重单）。pool 字段保留，但领单不再看它。"""
    return True


def _heavy_args(worker: str, heavy: bool = True) -> list:
    """（?9 是否领重型单，其后每个重型步两个：能让区间含它的 from 取值、让区间不含它的 to 取值）。
    ``heavy`` 见 machine_heavy（现在恒为真）；旧的名字前缀规则和 GUJI_JOBS_HEAVY_POOL 已删。"""
    from ..recompute.triggers import DEFAULT_ORDER
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_JOBS_HEAVY_POOL", "不用设：领单已不分轻重，任何在线机器都领任何单")
    out: list = [1 if heavy else 0]
    for h in HEAVY_STEPS:
        i = DEFAULT_ORDER.index(h)
        out += [json.dumps(list(DEFAULT_ORDER[:i + 1])), json.dumps(list(DEFAULT_ORDER[:i]))]
    return out


#: 派单模式（用户 12-21 定；12-22 协调者补）：交单缺省走派单（优先级 1000，自领不领），但 1000 的单排了 DISPATCH_WAIT_MIN 分钟
#: 还没被派出去（没有 dispatch 事件），就放给自领机领——由领单这侧按排队时间判断，派单器停了单子也不会卡死。
#: 单上 spec.dispatch_only＝真的只要派单（钉了 dispatch.TARGET 的机器）：不降。0＝关闭降级（回到纯 1000＝只派单）。
#: 总开关：GUJI_JOBS_DISPATCH_WAIT_MIN（领单侧）与 jobs/cli.py 的 DEFAULT_PRIORITY（交单侧，GUJI_JOBS_DEFAULT_PRIORITY 可改回 100）。
#: 暂缓（hold，如换包暂缓的册）＝把排队中的单 bump 到优先级 2000：兜底条件只认 =1000，2000 永远不放给自领；解除 bump 回 1000。GUJI_JOBS_DISPATCH_WAIT_MIN=0＝不放给自领（纯派单），不是立即可领。
DISPATCH_WAIT_MIN = float(os.environ.get("GUJI_JOBS_DISPATCH_WAIT_MIN") or 10)      # 0＝不放给自领（纯派单）；每台执行机各读各的


def _fallback_cond() -> str:
    if DISPATCH_WAIT_MIN <= 0:
        return "0"
    cut = f"strftime('%Y-%m-%dT%H:%M:%fZ','now','-{int(DISPATCH_WAIT_MIN * 60)} seconds')"
    return (f"(j.priority = 1000 AND j.updated_at <= {cut}"
            f" AND coalesce(json_extract(j.spec, '$.dispatch_only'), 0) = 0"
            f" AND NOT EXISTS (SELECT 1 FROM event e WHERE e.job_id = j.id AND e.stage = 'dispatch' AND e.at > {cut}))")


#: 同册抢单（12-23 Ops 查到的竞态：#31052/#31053、#31039/#31041、#30931）：派单器派出的单在被领走前不算「在跑」，
#: 自领机会先领走同册的另一张，派出去的那张到了机器上就领不到。自领（不指定单号）时，同书同册有一张「queued 且 N 分钟内有
#: dispatch 事件」的别的单，就不领这一张；超过 N 分钟没被领走就放开（派单机失联等）。派单领自己那张（指定单号）不受影响。
#: GUJI_JOBS_DISPATCH_HOLD_MIN 改分钟数，0＝关闭。
DISPATCH_HOLD_MIN = float(os.environ.get("GUJI_JOBS_DISPATCH_HOLD_MIN") or 10)


def _hold_cond() -> str:
    if DISPATCH_HOLD_MIN <= 0:
        return "1"
    cut = f"strftime('%Y-%m-%dT%H:%M:%fZ','now','-{int(DISPATCH_HOLD_MIN * 60)} seconds')"
    return ("(?4 IS NOT NULL OR j.book IS NULL OR NOT EXISTS (SELECT 1 FROM job r WHERE r.status = 'queued' AND r.id <> j.id"
            " AND r.book = j.book AND coalesce(r.book_id, '') = coalesce(j.book_id, '')"
            f" AND EXISTS (SELECT 1 FROM event e WHERE e.job_id = r.id AND e.stage = 'dispatch' AND e.at > {cut})))")


#: 自领「同书优先」的年龄上限（分钟）
AFFINITY_WINDOW_MIN = 30


_PICK = """
SELECT j.id FROM job j
WHERE j.status = 'queued'
  AND NOT EXISTS (SELECT 1 FROM job d WHERE d.id IN (SELECT value FROM json_each(j.depends_on)) AND d.status <> 'succeeded')
  AND (j.book IS NULL OR NOT EXISTS (SELECT 1 FROM job r WHERE r.status = 'running' AND r.book = j.book
       AND coalesce(r.book_id, '') = coalesce(j.book_id, '')))
  AND (?3 IS NULL OR j.kind IN (SELECT value FROM json_each(?3)))
  AND (?4 IS NULL OR j.id = ?4)
  AND (j.priority < 1000 OR ?4 IS NOT NULL OR {fallback})   -- 优先级 ≥1000＝只接派单（run-one 指定单号）；排了 N 分钟没派出去的放给自领
  AND (?7 IS NULL OR coalesce(j.book_id, ?8) NOT IN (SELECT value FROM json_each(?7)))
  AND (j.run_after IS NULL OR j.run_after <= {now} OR ?4 IS NOT NULL)
  AND coalesce(json_extract(j.spec, '$.manager_min_n'), 0) <= ?6
  AND coalesce(json_extract(j.spec, '$.manager_max_n'), 999999999999) >= ?6
  AND NOT EXISTS (SELECT 1 FROM json_each(coalesce(json_extract(j.spec, '$.needs_deps'), '[]')) nd
                  WHERE nd.value IN (SELECT value FROM json_each(?{deps})))   -- 单要的包（spec.needs_deps）本机没装就不领
  AND coalesce(json_extract(j.spec, '$.disk_min_gb'), 0) <= ?{free}   -- 单要的磁盘下限（GB）：本机现有空闲不够就不领（#30311 整库嵌入写满盘）
  AND (?9 = 1 OR j.kind NOT IN ('rerun', 'ab', 'bench', 'roundcheck')
       OR (j.kind IN ('rerun', 'ab') AND NOT ({heavy})))
  AND {hold}   -- 同册有刚派出去、还没被领走的单：自领不抢（见 DISPATCH_HOLD_MIN）
ORDER BY j.priority,
  EXISTS (SELECT 1 FROM attempt l WHERE l.job_id = j.id AND l.outcome = 'lost') DESC,
  EXISTS (SELECT 1 FROM attempt f WHERE f.job_id = j.id AND f.worker = ?2 AND f.outcome = 'failed'),
  (?5 IS NOT NULL AND coalesce(j.book_id, ?8) IS ?5      -- ?5＝本机上一单的书 ID（不是册号）
   -- 只在同优先级里、且比最早在排的单晚交不超过 AFFINITY_WINDOW_MIN 分钟时才优先：整批铺的书不能一直压住别的书
   AND j.created_at <= (SELECT strftime('%Y-%m-%dT%H:%M:%fZ', min(q.created_at), '+{window} minutes') FROM job q
        WHERE q.status = 'queued' AND q.priority = j.priority AND q.depends_on = '[]'
          AND (q.run_after IS NULL OR q.run_after <= {now}))) DESC, j.created_at, j.id
LIMIT 1""".format(now=NOW, heavy=_heavy_cond(), free=10 + 2 * len(HEAVY_STEPS), deps=11 + 2 * len(HEAVY_STEPS), fallback=_fallback_cond(), hold=_hold_cond(), window=AFFINITY_WINDOW_MIN)


#: 单上 spec.needs_deps 里可能出现的包（见 submit_gate.STEP_NEEDS）：本机 find_spec 找不到＝没装，领单／派单跳过这类单。

def _local_missing_deps() -> list[str]:
    import importlib.util
    from .spec import known_deps
    out = []
    for p in known_deps():
        try:
            if importlib.util.find_spec(p) is None:
                out.append(p)
        except Exception:  # noqa: BLE001
            out.append(p)
    return out


def _local_free_gb() -> float:
    """本机家目录所在盘现有空闲 GiB（=字节/2^30；名字里的「gb」都是这个口径，机器表 disk_free_gb、单上 disk_min_gb、本闸一致；领单闸比 spec.disk_min_gb 用）；量不出就当无限，不拦。"""
    try:
        import shutil
        return shutil.disk_usage(os.path.expanduser("~")).free / 2**30
    except OSError:
        return 1e9


def _claim_stmts(t, worker, session, affinity, kinds, only, lease_min, skip_books=None,
                 heavy: bool = True) -> list[tuple[str, list]]:
    from .spec import version_n
    from .. import __version__
    from .spec import book_id
    pick_args = [t, worker, json.dumps(kinds) if kinds else None, only, affinity, version_n(__version__),
                 json.dumps(skip_books) if skip_books else None, book_id({}) or "", *_heavy_args(worker, heavy),
                 _local_free_gb(), json.dumps(_local_missing_deps())]
    return [
        (f"UPDATE job SET status = 'running', attempts = attempts + 1, started_at = coalesce(started_at, {NOW}),"
         f" stage = 'claimed', progress = NULL, error = NULL, run_after = NULL, updated_at = {NOW}, mark = ?1"
         f" WHERE id = ({_PICK}) RETURNING *", pick_args),
        ("INSERT INTO attempt (job_id, n, worker, session, host, cv_commit, lease_until, mark)"
         " SELECT j.id, (SELECT coalesce(max(n), 0) + 1 FROM attempt WHERE job_id = j.id), ?2, ?3, ?4,"
         f" json_extract(j.spec, '$.cv'), {_plus('?5')}, ?1"
         " FROM job j WHERE j.mark = ?1 AND j.status = 'running' RETURNING *",
         [t, worker, session, socket.gethostname(), lease_min]),
        (_ev("a.job_id", "a.id", "claim", "info", "a.worker || ' 领单（第 ' || a.n || ' 次）'",
             "FROM attempt a WHERE a.mark = ?1"), [t]),
    ]


#: 连续失联退避已取消（12-16 Sheldon 定）：不再因连续失联而不领单，失联历史不限制领单。
#: 重型／轻型也不再区分（同日 Sheldon 定「以后不分轻重单」），见 machine_heavy。


def why_unclaimable(conn, job_id: int) -> list[str]:
    """指定单号（派单 run-one）领不到时，逐条列出没过的条件，让派单服务据此换机或跳过。
    条件与 `_PICK` 对应：状态、依赖、同册互斥、manager 版本上下限；排空与 run_after 对指定单号不挡。"""
    from .spec import version_n
    from .. import __version__
    why: list[str] = []
    rows = conn.q("SELECT status, book, book_id, depends_on, spec, priority FROM job WHERE id = ?", [job_id])
    if not rows:
        return [f"#{job_id} 不存在"]
    j = rows[0]
    if j["status"] != "queued":
        why.append(f"状态是 {j['status']}，不是 queued（已被领走或已结束）")
        return why
    try:
        deps = j["depends_on"] if isinstance(j["depends_on"], list) else json.loads(j["depends_on"] or "[]")
    except ValueError:
        deps = []
    if deps:
        bad = conn.q("SELECT id, status FROM job WHERE id IN (SELECT value FROM json_each(?)) AND status <> 'succeeded'",
                     [json.dumps(deps)])
        if bad:
            why.append("依赖没成功：" + "、".join(f"#{b['id']}({b['status']})" for b in bad))
    if j["book"] is not None:
        run = conn.q("SELECT id, kind FROM job WHERE status = 'running' AND book = ? AND coalesce(book_id, '') = coalesce(?, '')"
                     " AND id <> ?", [j["book"], j["book_id"], job_id])
        if run:
            why.append("同册互斥：同书同册已有在跑的单 " + "、".join(f"#{r['id']}({r['kind']})" for r in run))
    spec = j["spec"] if isinstance(j["spec"], dict) else json.loads(j["spec"] or "{}")
    mine = version_n(__version__)
    lo, hi = spec.get("manager_min_n") or 0, spec.get("manager_max_n") or 999999999999
    if lo > mine:
        why.append(f"本机 manager {__version__} 低于单要求（需 ≥{spec.get('manager_min')}）")
    if hi < mine:
        why.append(f"本机 manager {__version__} 高于单允许的上限")
    miss = [d for d in (spec.get("needs_deps") or []) if d in _local_missing_deps()]
    if miss:
        why.append(f"本机没装 {'、'.join(miss)}（单要跑到需要它的步）")
    need = spec.get("disk_min_gb") or 0
    if need and _local_free_gb() < need:
        why.append(f"本机磁盘空闲 {_local_free_gb():.1f} GB，低于单要求（需 ≥{need:g} GB）")
    return why


# ── 自领机失联退避（用户 12-22 定，恢复 12-16 取消的规则）──────────────────────
#: 自领机 2 小时内失联 ≥N 次且这段时间没有一张跑成 → 停领 PAUSE_H 小时。只管自领机（enabled=1 且不指定单号），派单机不受影响。
#: N=0 关闭。解除：`guji job machine unbackoff <机器>`（备注里记一个时间戳，之前的失联不再算），或 GUJI_JOBS_BACKOFF_N=0。
BACKOFF_N = int(os.environ.get("GUJI_JOBS_BACKOFF_N") or 3)
BACKOFF_WINDOW_H = float(os.environ.get("GUJI_JOBS_BACKOFF_WINDOW_H") or 2)
BACKOFF_PAUSE_H = float(os.environ.get("GUJI_JOBS_BACKOFF_PAUSE_H") or 4)
BACKOFF_CHECK_S = 300                                   # 每台机器每 5 分钟查一次退避（原 60 秒＝每次空闲轮询都多两个库请求；进出退避最多晚 4 分钟）
_BACKOFF_RE = re.compile(r"\[退避已解除@(\d{4}-\d\d-\d\dT[\d:.]+Z?)\]")
#: 下限：没在退避的在线自领机（enabled=1、5 分钟内报过到）扣掉这一台后少于 BACKOFF_MIN_LEFT 台，就不让它进退避（失联高发时别把自领机全停光）
BACKOFF_MIN_LEFT = int(os.environ.get("GUJI_JOBS_BACKOFF_MIN_LEFT") or 5)
_backoff_cache: dict[str, tuple[float, dict | None]] = {}
_floor_noted: set[str] = set()


def self_claim_free_n(conn) -> int:
    """在线、没在退避的自领机数（machine.enabled=1 且 worker 5 分钟内报过到、备注不是「退避到…」）。表只几十行。"""
    r = conn.q("SELECT count(*) AS n FROM worker w JOIN machine m ON m.id = w.name WHERE m.enabled = 1 AND w.state <> 'stopped'"
               " AND w.seen_at > strftime('%Y-%m-%dT%H:%M:%fZ','now','-5 minutes') AND coalesce(w.note, '') NOT LIKE '退避到%'")
    return int(r[0]["n"]) if r else 0


def _iso(ts) -> datetime | None:
    if not ts:
        return None
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def backoff_decide(rows: list[dict], now: datetime, *, note: str | None = None, n: int | None = None,
                   window_h: float | None = None, pause_h: float | None = None) -> dict | None:
    """纯函数。rows＝这台机器近期收尾的 attempt（outcome、finished_at）。返回 None＝不退避；
    否则 {until, lost_n, last_lost, job_id}。以最近一次失联 L 为准：L 之前 window_h 小时内失联 ≥n 次，
    且 L 前 window_h 小时起到现在没有一张跑成，且 now < L+pause_h → 退避。备注里 [退避已解除@时间] 之前的失联不算。"""
    n = BACKOFF_N if n is None else n
    window_h = BACKOFF_WINDOW_H if window_h is None else window_h
    pause_h = BACKOFF_PAUSE_H if pause_h is None else pause_h
    if n <= 0:
        return None
    m = _BACKOFF_RE.findall(note or "")
    clear = max((c for c in (_iso(x) for x in m) if c), default=None)
    lost = []
    for r in rows:
        t = _iso(r.get("finished_at"))
        if t and r.get("outcome") == "lost" and (clear is None or t > clear):
            lost.append((t, r))
    if not lost:
        return None
    lost.sort(key=lambda x: x[0])
    last, lr = lost[-1]
    lo = last - timedelta(hours=window_h)
    k = sum(1 for t, _ in lost if t >= lo)
    if k < n:
        return None
    if any(r.get("outcome") == "succeeded" and (_iso(r.get("finished_at")) or lo) >= lo for r in rows):
        return None
    until = last + timedelta(hours=pause_h)
    if now >= until:
        return None
    return {"until": until, "lost_n": k, "last_lost": last, "job_id": lr.get("job_id")}


def backoff_rows(conn, worker: str, hours: float = 8) -> list[dict]:
    """只读小查询：按 attempt 主键最近一段（约 4000 条）取这台机器的收尾记录，不全表扫。"""
    lo = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return conn.q(
        "SELECT job_id, outcome, finished_at FROM attempt WHERE id > coalesce((SELECT max(id) FROM attempt), 0) - 4000"
        " AND worker = ?1 AND finished_at > ?2 AND outcome IN ('lost', 'succeeded')", [worker, lo])


def backoff_state(conn, worker: str, pol: dict | None = None, *, now: datetime | None = None, note: str | None = None) -> dict | None:
    """带缓存（每机每 BACKOFF_CHECK_S 秒查一次库）的退避判断。"""
    if BACKOFF_N <= 0:
        return None
    t = time.time()
    hit = _backoff_cache.get(worker)
    if hit and t - hit[0] < BACKOFF_CHECK_S:
        return hit[1]
    if note is None:
        try:
            r = conn.q("SELECT note FROM machine WHERE id = ?", [worker]) if machine_table_exists(conn) else []
            note = (r[0]["note"] if r else None)
        except Exception:
            note = None
    try:
        st = backoff_decide(backoff_rows(conn, worker), now or datetime.now(timezone.utc), note=note)
        if st and not (hit and hit[1]) and BACKOFF_MIN_LEFT > 0:      # 新进退避前看下限
            left = self_claim_free_n(conn) - 1
            if left < BACKOFF_MIN_LEFT:
                if worker not in _floor_noted and st.get("job_id"):
                    _floor_noted.add(worker)
                    conn.batch([("INSERT INTO event (job_id, stage, level, msg) VALUES (?, 'backoff', 'warn', ?)",
                                 [st["job_id"], f"{worker} 本该退避（{BACKOFF_WINDOW_H:g} 小时内失联 {st['lost_n']} 次、没跑成），"
                                                f"但没在退避的在线自领机只剩 {left + 1} 台，扣掉它不足 {BACKOFF_MIN_LEFT} 台，这次不退避"])])
                st = None
    except Exception:                                   # 查不到就不退避（别因为退避判断把机器全停了）
        st = None
    _backoff_cache[worker] = (t, st)
    return st


def _backoff_event(conn, worker: str, st: dict | None, was: dict | None) -> None:
    """进入／结束退避各记一条事件（挂在最近那张失联单上，stage=backoff），workers 的备注里也写。"""
    if st and not was and st.get("job_id"):
        msg = (f"{worker} 自领机退避：{BACKOFF_WINDOW_H:g} 小时内失联 {st['lost_n']} 次、没有跑成，"
               f"停领到 {st['until']:%Y-%m-%dT%H:%MZ}（解除：guji job machine unbackoff {worker}）")
    elif was and not st and was.get("job_id"):
        msg = f"{worker} 自领机退避结束，恢复领单"
        st = was
    else:
        return
    try:
        conn.batch([("INSERT INTO event (job_id, stage, level, msg) VALUES (?, 'backoff', 'warn', ?)",
                     [st["job_id"], msg])])
    except Exception:
        pass


def machine_unbackoff(conn, mid: str) -> bool:
    """手动解除退避：在机器备注里记 [退避已解除@时间]，此前的失联不再算。"""
    _need_machine_table(conn)
    stamp = f"[退避已解除@{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}]"
    got = conn.batch([("UPDATE machine SET note = trim(coalesce(note, '') || ' ' || ?2) WHERE id = ?1 RETURNING id",
                       [mid, stamp])])[0]
    _backoff_cache.pop(mid, None)
    return bool(got)



def claim(conn, worker: str, *, session=None, affinity=None, kinds=None, only=None,
          seen: dict | None = None, reap_too: bool = False, skip_books: list[str] | None = None) -> tuple[dict, dict] | None:
    """领一条可跑的单，返回 (job, attempt)；没有就 None。

    ``seen`` 给了就在同一批里报到（领到记 busy＋单号，没领到记 idle），``reap_too`` 先顺手收回过期领单——
    执行方空闲轮询一次只发一个请求（D1 按请求和读行计费）。"""
    from .store import LEASE_MIN, LOST_FREE
    pol = machine_policy(conn, worker)
    if pol is not None and not pol["enabled"] and only is None:
        # 排空中的机器：不领新单（指定单号的派单 run-one 例外：派单模式的机器排空＝不自领，只接派来的单），但照常报到（看板上显示在线、没领）
        if seen is not None:
            conn.batch([_seen_stmt(worker, **{"state": "idle", **{k: v for k, v in seen.items() if k != "job_id"}})])
        return None
    if only is None and pol is not None and pol["enabled"] and BACKOFF_N > 0:
        was = (_backoff_cache.get(worker) or (0, None))[1]
        st = backoff_state(conn, worker, pol)
        if bool(st) != bool(was):
            _backoff_event(conn, worker, st, was)
        if st:
            if seen is not None:
                sn = {k: v for k, v in seen.items() if k not in ("job_id", "note")}
                conn.batch([_seen_stmt(worker, **{"state": "idle", **sn,
                                                  "note": f"退避到{st['until']:%m-%d %H:%MZ}（失联{st['lost_n']}次）"})])
            return None
        if was and seen is not None:
            seen = {**seen, "note": "退避已结束"}
    t = _tag()
    stmts = _reap_stmts(_tag(), LOST_FREE) if reap_too else []
    off = len(stmts)
    stmts += _claim_stmts(t, worker, session, affinity, kinds, only, LEASE_MIN, skip_books,
                          heavy=machine_heavy(pol, worker))
    if seen is not None:
        stmts.append(_seen_stmt(worker, mark=t, **{"state": "idle", **{k: v for k, v in seen.items()
                                                                       if k != "job_id"}}))
    res = conn.batch(stmts)
    if not res[off]:
        return None
    return res[off][0], res[off + 1][0]


def heartbeat(conn, attempt_id: int, *, stage=None, progress=None, seen: dict | None = None) -> str:
    from .store import LEASE_MIN
    stmts = [
        (f"UPDATE attempt SET heartbeat_at = {NOW}, lease_until = {_plus('?2')}"
         " WHERE id = ?1 AND finished_at IS NULL RETURNING job_id", [attempt_id, LEASE_MIN]),
        (f"UPDATE job SET stage = coalesce(?2, stage), progress = coalesce(?3, progress), updated_at = {NOW}"
         " WHERE id = (SELECT job_id FROM attempt WHERE id = ?1 AND finished_at IS NULL) RETURNING cancel_requested",
         [attempt_id, stage, progress]),
    ]
    if seen is not None:
        stmts.append(_seen_stmt(**seen, only_if_attempt=attempt_id))
    res = conn.batch(stmts)
    if not res[0]:
        return "lost"
    return "cancel" if (res[1] and res[1][0]["cancel_requested"]) else ""


def event(conn, job_id, attempt_id, stage, msg, *, level="info", secs=None, data=None) -> None:
    conn.batch([("INSERT INTO event (job_id, attempt_id, stage, level, msg, secs, data) VALUES (?,?,?,?,?,?,?)",
                 [job_id, attempt_id, stage, level, msg[:4000], secs,
                  json.dumps(data, ensure_ascii=False) if data is not None else None])])


def add_result(conn, job_id, attempt_id, kind, name, *, location=None, data=None) -> None:
    conn.batch([("INSERT INTO result (job_id, attempt_id, kind, name, location, data) VALUES (?,?,?,?,?,?)",
                 [job_id, attempt_id, kind, name, location,
                  json.dumps(data, ensure_ascii=False) if data is not None else None])])


_FINISH_WORD = ("CASE {s} WHEN 'succeeded' THEN '完成' WHEN 'failed' THEN '失败' WHEN 'blocked' THEN '拦下（检查没过）'"
                " WHEN 'cancelled' THEN '已停' WHEN 'queued' THEN '失败，退回排队重试' END")


def finish(conn, job_id, attempt_id, outcome, *, error=None, exit_code=None, log_tail=None) -> None:
    """收尾。同 store.finish：领单已被收回（旧会话醒来）只记一条事件，不动任务状态。"""
    from .store import RETRY_BACKOFF_MIN, TRANSIENT, TRANSIENT_DELAY_S
    t = _tag()
    env = 1 if (error or "").startswith(("环境：", TRANSIENT)) else 0
    transient = 1 if (error or "").startswith(TRANSIENT) else 0
    delay = TRANSIENT_DELAY_S[0] + int(random.random() * (TRANSIENT_DELAY_S[1] - TRANSIENT_DELAY_S[0]))
    tail = (log_tail or "")[-8000:] or None
    # 同一条单连续两次报同一个环境错（error 与上次一字不差，瞬时超时除外）＝不是机器的毛病：停派，落 failed 通知提交方（12-22 #30776 在两台机器上报同样的错、又自动退回再派）
    st = ("CASE WHEN ?3 = 'failed' AND attempts < max_attempts AND ?4 = 1 AND (?7 = 1 OR error IS NOT ?5)"
          " THEN 'queued' ELSE ?3 END")
    conn.batch([
        # 已被收回：只记事件
        (_ev("?1", "a.id", "finish", "warn",
             "'这次领单已被收回（' || coalesce(a.outcome, '?') || '），旧会话醒来报「' || ?3 || '」不改任务状态'"
             " || CASE WHEN ?4 IS NULL THEN '' ELSE '：' || ?4 END",
             "FROM attempt a WHERE a.id = ?2 AND a.finished_at IS NOT NULL"), [job_id, attempt_id, outcome, error]),
        (f"UPDATE attempt SET finished_at = {NOW}, outcome = ?2, exit_code = ?3, log_tail = ?4, mark = ?5"
         " WHERE id = ?1 AND finished_at IS NULL", [attempt_id, outcome, exit_code, tail, t]),
        (f"UPDATE job SET status = {st}, error = ?5, updated_at = {NOW}, mark = ?6,"
         f" finished_at = CASE WHEN {st} = 'queued' THEN NULL ELSE {NOW} END,"
         f" stage = CASE WHEN {st} = 'queued' THEN NULL ELSE stage END,"
         f" run_after = CASE WHEN {st} = 'queued' THEN CASE WHEN ?7 = 1 THEN {_secs_plus('?8')}"
         f"   ELSE {_plus('(?9 * attempts)')} END END"
         " WHERE id = ?1 AND EXISTS (SELECT 1 FROM attempt WHERE id = ?2 AND mark = ?6)",
         [job_id, attempt_id, outcome, env, error, t, transient, delay, RETRY_BACKOFF_MIN]),
        ("INSERT INTO event (job_id, attempt_id, stage, level, msg) SELECT id, ?2, 'finish',"
         " CASE WHEN status = 'succeeded' THEN 'info' ELSE 'warn' END,"
         f" {_FINISH_WORD.format(s='status')} || CASE WHEN ?3 IS NULL THEN '' ELSE '：' || ?3 END"
         " FROM job WHERE id = ?1 AND mark = ?4", [job_id, attempt_id, error, t]),
    ])


#: 失败／拦下的单不等整批：收尾满这么多分钟就单独通知（同人这段时间里的失败合成一条）。
#: 以前要等提交人名下没有排队／在跑的单才发，长期有单在队的人（WYG 12-06～12-09 失败 6 条）一条都收不到。
FAIL_NOTIFY_MIN = float(os.environ.get("GUJI_JOBS_FAIL_NOTIFY_MIN", "5"))
#: 成功／取消的单同理（12-11 Book/T41：只等「名下没有排队／在跑」或「整批结束」，长期有单在队的线完成后平均晚 50–240 分钟才收到通知）：
#: 收尾满这么多分钟就通知，同人同批这段时间收尾的合成一条。通知本身最迟再等一次通知时机（执行方收尾一条单，或空闲每 5 轮一次）。
DONE_NOTIFY_MIN = _res.get("JOBS_DONE_NOTIFY_MIN")


_BATCH = "json_extract({t}.spec, '$.batch')"
#: 同提交人同批次里还有没结束的单（重复单看它指向的那条）
_BATCH_OPEN = ("EXISTS (SELECT 1 FROM job q WHERE q.submitted_by = {t}.submitted_by"
               " AND json_extract(q.spec, '$.batch') = json_extract({t}.spec, '$.batch')"
               " AND (q.status IN ('queued', 'running') OR (q.status = 'duplicate' AND EXISTS"
               "  (SELECT 1 FROM job o WHERE o.id = q.duplicate_of AND o.status IN ('queued', 'running')))))")


def notify_due(conn) -> list[dict]:
    """认领该通知的终态单，按（提交人，批次）分组返回。三条规则（任一满足即认领）：

    1. failed／blocked 单收尾满 FAIL_NOTIFY_MIN 分钟、succeeded／cancelled 单收尾满 DONE_NOTIFY_MIN 分钟：不等别的单，先通知
       （同人同批这段时间的合成一条；成功单别再等「名下没有在跑的单」，12-11 起）；
    2. 带批次（spec.batch，`guji job submit --batch`）的单：同提交人同批次全部结束（重复单看它指向的那条）就整批通知一次；
    3. 不带批次的单：照旧，提交人名下没有排队／在跑的无批次单时通知。

    返回 [{by, batch, done, total, counts, jobs:[...]}]：done＝该批是否已全部结束，total／counts 是整批（含早先已通知的）单数。"""
    fail_cut = "strftime('%Y-%m-%dT%H:%M:%fZ','now','-' || ?1 || ' minutes')"
    done_cut = "strftime('%Y-%m-%dT%H:%M:%fZ','now','-' || ?2 || ' minutes')"
    rows = conn.batch([(
        # INDEXED BY：不钉的话 D1 走 job_status（status 等值）把 1.4 万行终态单全读一遍；部分索引 job_unnotified 只含没通知的（通常 0 行）。
        f"UPDATE job INDEXED BY job_unnotified SET notified_at = {NOW}"
        f" WHERE notified_at IS NULL AND status IN {_TERM_SQL} AND ("
        f"   (status IN ('failed', 'blocked') AND finished_at <= {fail_cut})"
        f"   OR (status IN ('succeeded', 'cancelled') AND finished_at <= {done_cut})"
        f"   OR ({_BATCH.format(t='job')} IS NOT NULL AND NOT {_BATCH_OPEN.format(t='job')})"
        f"   OR ({_BATCH.format(t='job')} IS NULL AND NOT EXISTS (SELECT 1 FROM job q WHERE q.submitted_by = job.submitted_by"
        "        AND q.status IN ('queued', 'running') AND json_extract(q.spec, '$.batch') IS NULL)))"
        " RETURNING id, kind, book, status, error, submitted_by, json_extract(spec, '$.why') AS why,"
        " json_extract(spec, '$.batch') AS batch",
        [FAIL_NOTIFY_MIN, DONE_NOTIFY_MIN])])[0]
    if not rows:
        return []
    # 单上的提醒（warn 事件）一起带回：重试成功前的失败、不挡单的补入账失败等，只看终态会漏（GM2 11-25 #17277）
    sql = ("SELECT job_id, stage, msg FROM event WHERE level = 'warn'"
           " AND job_id IN (SELECT value FROM json_each(?1)) ORDER BY id")
    warns = conn.batch([(sql, [json.dumps([r["id"] for r in rows])])])[0]
    for r in rows:
        r["warns"] = [f"{w['stage']}：{w['msg']}" if w.get("stage") else w["msg"]
                      for w in warns if w["job_id"] == r["id"]]
    groups: dict[tuple, list[dict]] = {}
    for r in sorted(rows, key=lambda r: r["id"]):
        groups.setdefault((r["submitted_by"], r.get("batch")), []).append(r)
    out = []
    for (by, batch), jobs in groups.items():
        g = {"by": by, "batch": batch, "jobs": jobs, "done": None, "total": None, "counts": None}
        if batch:
            st = conn.batch([(
                "SELECT j.status, (SELECT o.status FROM job o WHERE o.id = j.duplicate_of) AS dup_status FROM job j"
                " WHERE j.submitted_by = ?1 AND json_extract(j.spec, '$.batch') = ?2", [by, batch])])[0]
            counts: dict[str, int] = {}
            for x in st:
                k = x["dup_status"] if x["status"] == "duplicate" and x.get("dup_status") else x["status"]
                counts[k] = counts.get(k, 0) + 1
            g.update(total=len(st), counts=counts,
                     done=not any(k in ("queued", "running", "duplicate") for k in counts))
        out.append(g)
    return out


def notify_undo(conn, job_ids: list[int]) -> None:
    conn.batch([("UPDATE job SET notified_at = NULL WHERE id IN (SELECT value FROM json_each(?))",
                 [json.dumps(list(job_ids))])])


def _seen_stmt(name, *, state, session=None, job_id=None, runner=None, done=None, started=False, note=None,
               mark: str | None = None, only_if_attempt: int | None = None) -> tuple[str, list]:
    """执行方报到的 upsert。``mark`` 给了：state／job_id 按同批领单结果定（领到 busy＋单号，没领到 idle）。"""
    if mark is not None:
        st = "CASE WHEN EXISTS (SELECT 1 FROM job WHERE mark = ?10) THEN 'busy' ELSE ?5 END"
        jid = "(SELECT id FROM job WHERE mark = ?10)"
    else:
        st, jid = "?5", "?6"
    sql = ("INSERT INTO worker (name, session, host, runner, state, job_id, done, note)"
           f" SELECT ?1, ?2, ?3, ?4, {st}, {jid}, coalesce(?7, 0), ?8"
           + (" WHERE EXISTS (SELECT 1 FROM attempt WHERE id = ?11 AND finished_at IS NULL)" if only_if_attempt else
              " WHERE 1")
           + " ON CONFLICT (name) DO UPDATE SET session = coalesce(excluded.session, worker.session),"
           " host = excluded.host, runner = coalesce(excluded.runner, worker.runner), state = excluded.state,"
           " job_id = excluded.job_id, done = coalesce(?7, worker.done), note = coalesce(excluded.note, worker.note),"
           f" seen_at = {NOW}, started_at = CASE WHEN ?9 THEN {NOW} ELSE worker.started_at END")
    args = [name, session, socket.gethostname(), runner, state, job_id, done, note, 1 if started else 0, mark,
            only_if_attempt]
    return sql, args[:11 if only_if_attempt else 10 if mark is not None else 9]   # sqlite 要求参数个数＝最大编号


def worker_seen(conn, name, *, state, session=None, job_id=None, runner=None, done=None, started=False,
                note=None) -> None:
    conn.batch([_seen_stmt(name, state=state, session=session, job_id=job_id, runner=runner, done=done,
                           started=started, note=note)])


def workers(conn, minutes: int = 5) -> list[dict]:
    return conn.q(
        "SELECT w.*, (w.state <> 'stopped' AND w.seen_at > strftime('%Y-%m-%dT%H:%M:%fZ','now','-' || ? || ' minutes'))"
        " AS online FROM worker w ORDER BY online DESC, w.seen_at DESC", [minutes])


def live_workers(conn, minutes: int = 3) -> list[dict]:
    return conn.q(
        "SELECT a.worker, a.session, a.job_id, a.heartbeat_at FROM attempt a WHERE a.finished_at IS NULL"
        " AND a.heartbeat_at > strftime('%Y-%m-%dT%H:%M:%fZ','now','-' || ? || ' minutes')"
        " ORDER BY a.heartbeat_at DESC", [minutes])


def queue_depth(conn) -> int:
    return int(conn.q("SELECT count(*) AS n FROM job WHERE status = 'queued'")[0]["n"])


# ── 机器注册表 machine（2026-12-09）：登记、心跳、看板与管理 ─────────────────────

class MachineConflict(Exception):
    """同一个 id 已被别的 uuid 登记（另一台机器），本机不能用这个 id。"""


class MachineUnknown(Exception):
    """没登记过，或 uuid 对不上（心跳只认已登记、uuid 相符的机器）。"""


_MACHINE_COLS = ("id", "name", "machine_uuid", "env_kind", "provider", "os", "arch", "cpu_cores", "mem_gb", "disk_gb",
                 "disk_free_gb", "gpu", "python_ver", "torch_ver", "cv_version", "manager_version", "bootstrap_ver",
                 "caps")
_MACHINE_ENV_KINDS = ("claude-cloud", "wsl", "server")


def _machine_row(m: dict) -> dict:
    row = {c: m.get(c) for c in _MACHINE_COLS if c != "machine_uuid"}
    row["machine_uuid"] = m.get("uuid") or m.get("machine_uuid")
    row["caps"] = json.dumps(m.get("caps") or [])
    row["name"] = row["id"]
    return row


def machine_register(conn, m: dict) -> str:
    """机器登记：upsert 自报字段。``pool`` 只在第一次登记时取 ``pool_default``，之后不覆盖（管理员的设定保留）。
    同 id 已登记别的 uuid → MachineConflict（条件 upsert，一条语句内判，不会两台都进）。"""
    _need_machine_table(conn)
    import re
    row = _machine_row(m)
    if not re.fullmatch(r"(srv|wsl|cc|gemini)-[A-Za-z0-9]+-[0-9]+", row["id"] or ""):
        raise ValueError(f"机器 id 格式不对：{row['id']!r}")
    if not row["machine_uuid"]:
        raise ValueError("缺 uuid")
    if row["env_kind"] not in _MACHINE_ENV_KINDS:
        raise ValueError(f"env_kind 不认：{row['env_kind']!r}")
    pool = m.get("pool_default") if m.get("pool_default") in MACHINE_POOLS else "light"
    takeover = bool(m.get("takeover")) and row["env_kind"] == "claude-cloud"
    cols = list(_MACHINE_COLS)
    vals = [row.get(c) for c in cols]
    marks = ",".join(f"?{i + 1}" for i in range(len(cols)))
    sql = (f"INSERT INTO machine ({', '.join(cols)}, pool, seen_at) VALUES ({marks}, ?{len(cols) + 1}, {NOW})"
           f" ON CONFLICT (id) DO UPDATE SET "
           + ", ".join(f"{c} = excluded.{c}" for c in cols if c != "id")
           + f", seen_at = {NOW}"
           # Claude 云端容器会重置、本机 uuid 留不住：cc 机器可带 takeover 接管 id（srv／wsl 仍严格按 uuid 判）
           + ("" if takeover else " WHERE machine.machine_uuid = excluded.machine_uuid") + " RETURNING id")
    got = conn.batch([(sql, vals + [pool])])[0]
    if not got:
        raise MachineConflict(row["id"])
    return row["id"]


def machine_report(conn, m: dict) -> None:
    """机器心跳：只刷新磁盘、版本与 seen_at；必须已登记且 uuid 相符。"""
    _need_machine_table(conn)
    uid = m.get("uuid") or m.get("machine_uuid")
    got = conn.batch([(
        f"UPDATE machine SET disk_free_gb = ?2, cv_version = coalesce(?3, cv_version),"
        f" manager_version = coalesce(?4, manager_version), torch_ver = coalesce(?5, torch_ver),"
        f" bootstrap_ver = coalesce(?6, bootstrap_ver), seen_at = {NOW}"
        " WHERE id = ?1 AND machine_uuid = ?7 RETURNING id",
        [m.get("id"), m.get("disk_free_gb"), m.get("cv_version"), m.get("manager_version"), m.get("torch_ver"),
         m.get("bootstrap_ver"), uid])])[0]
    if not got:
        raise MachineUnknown(m.get("id"))
    if (m.get("ml_deps") is not None or m.get("sklearn_ver") is not None) and _has_opt_cols(conn):
        conn.batch([(f"UPDATE machine SET ml_deps = coalesce(?2, ml_deps), sklearn_ver = coalesce(?3, sklearn_ver)"
                     f" WHERE id = ?1 AND machine_uuid = ?4", [m.get("id"), m.get("ml_deps"), m.get("sklearn_ver"), uid])])


def machine_ls(conn, minutes: int = 5) -> list[dict]:
    """机器列表。在线与「最近」取 machine.seen_at（登记、心跳）和同名 worker.seen_at（执行方每轮领单都报到）里较新的：
    云端机没有看门进程刷 machine.seen_at，不用另加写入（D1 按请求计费）。"""
    _need_machine_table(conn)
    rows = conn.q(
        "SELECT m.*, w.seen_at AS worker_seen_at, w.state AS worker_state, w.runner AS worker_runner FROM machine m"
        " LEFT JOIN worker w ON w.name = m.id ORDER BY m.id")
    from datetime import datetime, timedelta, timezone

    def _dt(x):  # 列别名 worker_seen_at 不在 d1.TIME_COLS 里，可能是 ISO 字符串；统一成带时区 datetime
        if isinstance(x, str):
            x = datetime.fromisoformat(x.replace("Z", "+00:00"))
        if x is not None and x.tzinfo is None:
            x = x.replace(tzinfo=timezone.utc)
        return x

    cut = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    for r in rows:
        cands = [_dt(x) for x in (r.get("seen_at"), r.get("worker_seen_at")) if x]
        seen = max(cands) if cands else None
        r["seen_at"] = seen
        # 云端机没有 uuid 文件，machine 表心跳报不上，manager_version 列常年停在登记时的旧值（cc-C-15 写 0.7.158 实为 0.8.202）：
        # 同名 worker 每轮领单都报 runner 串（「<commit> m<runner版本> [p<准备段版本>] …」），列表以它为准，表里原值留在 manager_version_table。
        import re as _re
        mm = _re.search(r"(?:^|\s)m(\d[0-9A-Za-z.+-]*)", r.get("worker_runner") or "")
        pm = _re.search(r"(?:^|\s)p(\d[0-9A-Za-z.+-]*)", r.get("worker_runner") or "")
        r["manager_version_table"] = r.get("manager_version")
        if mm:
            r["manager_version"] = mm.group(1)
        r["prep_manager_version"] = pm.group(1) if pm else None
        r["online"] = bool(r["enabled"] and seen and seen > cut and r.get("worker_state") != "stopped")
    rows.sort(key=lambda r: (not r["online"], r["id"]))
    return rows


def machine_show(conn, mid: str) -> dict | None:
    _need_machine_table(conn)
    rows = conn.q("SELECT * FROM machine WHERE id = ?", [mid])
    if not rows:
        return None
    out = dict(rows[0])
    out["attempts"] = {r["outcome"]: r["n"] for r in conn.q(
        "SELECT outcome, count(*) AS n FROM attempt WHERE worker = ? AND finished_at IS NOT NULL GROUP BY outcome",
        [mid])}
    return out


def machine_set(conn, mid: str, *, pool: str | None = None, note: str | None = None,
                enabled: int | None = None) -> bool:
    """管理员改设定（pool／note／enabled）。drain＝enabled 0，undrain＝1，retire＝0 并记备注。"""
    _need_machine_table(conn)
    if pool is not None and pool not in MACHINE_POOLS:
        raise ValueError(f"pool 不认：{pool!r}")
    got = conn.batch([(
        "UPDATE machine SET pool = coalesce(?2, pool), note = coalesce(?3, note), enabled = coalesce(?4, enabled)"
        " WHERE id = ?1 RETURNING id", [mid, pool, note, enabled])])[0]
    return bool(got)
