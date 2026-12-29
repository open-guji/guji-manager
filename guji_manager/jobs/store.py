"""任务库的读写。连法看 databases.toml 的 ``[jobs]``：``d1-worker``／``sqlite``＝D1 独立库 guji-jobs（2026-11-22 用户定搬，见 ``store_d1``）。
下面各函数是 Postgres 写法（旧库已删，只剩 D1 一条路）；连接是 D1 的（``conn.is_d1``）就转给 ``store_d1`` 的同名函数。

任务库 11-03 从 Neon 切到美国机；Neon 项目 2026-11-19 已删，没有退路。`GUJI_JOBS_BRANCH` 只影响产物包的改动名。
领单：`FOR UPDATE SKIP LOCKED` 挑一条 queued，同册有在跑的就跳过（另有唯一索引兜底）；
领到就开一条 attempt，租约 `LEASE` 分钟，执行方每分钟心跳续租。会话死了租约过期，下一个执行方 `reap` 收回重排，
领满 `max_attempts` 次还没成就记 failed。
"""
from __future__ import annotations
from guji_manager import resources as _res

import json
import os
import socket
from importlib import resources

from .spec import book_id as _book_id

LEASE_MIN = int(os.environ.get("GUJI_JOBS_LEASE_MIN", "4"))
#: 执行机整机暂停导致的失联（租约过期）不是任务的错：每条单最多这么多次失联不占重试额度，超过的才占。0＝恢复旧行为。
#: 12-17 由 5 提到 10（后汉书 #27871 失联 7 次＋1 次 prep 失败就记失败；冻结醒来能续跑后失联本该更少）。
LOST_FREE = int(os.environ.get("GUJI_JOBS_LOST_FREE", "10"))


def lost_exhausted(attempts: int, max_attempts: int, lost: int, free: int | None = None) -> bool:
    """失联后这条单的重试额度是否用完。前 `free` 次失联不计入已用次数（平台暂停，不是单子的问题）。"""
    free = LOST_FREE if free is None else free
    return attempts - min(max(lost, 0), max(free, 0)) >= max_attempts
RETRY_BACKOFF_MIN = _res.get("JOBS_BACKOFF_MIN")   # 环境类失败重排后隔几分钟（×次数）
#: 瞬时超时（中心库一时慢、几十台同时拉库读超时）：仍是环境类、换个时间再试，但不计入连续环境失败暂停；重排时间随机错峰
TRANSIENT = "环境（瞬时）："
TRANSIENT_DELAY_S = (120, 600)          # 随机隔 2–10 分钟


def backend() -> str:
    """任务库现在连哪种：``pg``（美国机）或 ``d1``（含本机 sqlite）。"""
    from .. import dbconfig
    return "d1" if dbconfig.get("jobs")["driver"] in ("d1-worker", "sqlite") else "pg"


def enabled() -> bool:
    """本机能连任务库（有令牌）。"""
    from .. import dbconfig
    spec = dbconfig.get("jobs")
    if spec["driver"] == "sqlite":
        return True
    if spec["driver"] == "d1-worker":
        return bool(dbconfig.tokens("jobs"))
    return False


def connect():
    """开一条连接。Postgres 是 autocommit（写操作各自包在 `conn.transaction()` 里，读不留悬着的事务）；
    D1 是 ``d1.JobsConn``（一批一个事务）。"""
    if backend() == "d1":
        from . import d1
        return d1.connect()
    raise SystemExit("任务库已在 D1（databases.toml 的 [jobs]）；旧 Postgres 任务库 11-26 已删，没有退路。")


def connect_central():
    """连中心库（2026-11-18 起是 Cloudflare D1，经 Worker）。中心库的 progress 看板写这里，不随任务库切走。
    ``GUJI_JOBS_BRANCH`` 只给测试连中心库别的分支（分支直接按名字连）。"""
    from ..datastore.connect import connect as _connect
    br = os.environ.get("GUJI_JOBS_BRANCH")
    if br and br != "main":
        c = _connect(endpoint=br)
    else:
        c = _connect()
    c.autocommit = True
    return c


connect_neon = connect_central   # 旧名（中心库还在 Neon 时起的），留给老调用处


class DB:
    """断线自动重连的连接：`db(fn, *a)` 调 `fn(conn, *a)`，连接断了（隧道、Worker 一时不通）重连再试。

    执行方一跑几个小时，主线程那条连接中间可能长时间不用、被掐掉；进展、结果、收尾都经这里写，不因断线丢。
    """

    def __init__(self, factory=None):
        self.factory = factory or connect
        self.c = None

    def __call__(self, fn, *a, **kw):
        import time

        from ..datastore import d1conn
        from . import d1
        errs: tuple = (d1conn.OperationalError, d1.OperationalError)
        try:
            import psycopg
            errs += (psycopg.OperationalError, psycopg.InterfaceError, psycopg.errors.FeatureNotSupported)
        except ImportError:
            pass
        for i in range(6):
            try:
                if self.c is None or self.c.closed:
                    self.c = self.factory()
                return fn(self.c, *a, **kw)
            except errs:
                # FeatureNotSupported：表加列后老连接缓存的计划失效（cached plan must not change result type），重连即好
                self.close()
                if i == 5:
                    raise
                time.sleep(min(60, 3 * 2 ** i))

    def close(self) -> None:
        try:
            if self.c is not None:
                self.c.close()
        except Exception:       # noqa: BLE001
            pass
        self.c = None


def _d1(conn) -> bool:
    return getattr(conn, "is_d1", False)


def _routed(fn):
    """连接是 D1 的就转给 store_d1 的同名函数。"""
    import functools

    @functools.wraps(fn)
    def w(conn, *a, **kw):
        if _d1(conn):
            from . import store_d1
            return getattr(store_d1, fn.__name__)(conn, *a, **kw)
        return fn(conn, *a, **kw)
    return w


@_routed
def init(conn) -> None:
    sql = resources.files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")
    with conn.transaction():
        conn.execute(sql)


def _rows(cur) -> list[dict]:
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _one(cur) -> dict | None:
    r = _rows(cur)
    return r[0] if r else None


def who() -> str:
    """提交人／执行方的名字：GUJI_JOBS_WHO（如 A30），没有就主机名。"""
    return os.environ.get("GUJI_JOBS_WHO") or socket.gethostname()


# ── 提交与查看 ────────────────────────────────────────────────────────────

def submit(conn, spec: dict, h: str, *, by: str, why: str | None, priority: int = 100,
           depends_on: list[int] | None = None, again: bool = False) -> dict:
    """存一条任务。同指纹已有排队／在跑／成功的（且没给 again）就记成 duplicate 指向它。"""
    if _d1(conn):
        from . import store_d1
        return store_d1.submit(conn, spec, h, by=by, why=why, priority=priority, depends_on=depends_on, again=again,
                               book_id=spec["book"] and _book_id(spec))
    with conn.transaction():
        dup = None
        if not again:
            dup = _one(conn.execute(
                "SELECT id, status FROM jobs.job WHERE spec_hash=%s AND status IN ('queued','running','succeeded')"
                " ORDER BY (status='succeeded') DESC, id DESC LIMIT 1", (h,)))
        row = _one(conn.execute(
            "INSERT INTO jobs.job (kind, book, book_id, spec, spec_hash, status, priority, depends_on, duplicate_of,"
            " submitted_by, why, finished_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (spec["kind"], spec["book"], spec["book"] and _book_id(spec), json.dumps(spec, ensure_ascii=False), h,
             "duplicate" if dup else "queued", priority, depends_on or [], dup and dup["id"], by, why,
             None if not dup else _now(conn))))
        _event(conn, row["id"], None, "submit", f"{by} 提交" + (f"；与 #{dup['id']}（{dup['status']}）同一配置，不另跑"
                                                             if dup else ""))
    row["dup_status"] = dup and dup["status"]
    return row


def merge_pages(conn, job_id: int, old_hash: str, spec: dict, new_hash: str, by: str, msg: str) -> bool:
    """合并零碎单页重跑（jobs/merge_pages.py）：只有 D1 路径（旧 Postgres 任务库已删）。"""
    if _d1(conn):
        from . import store_d1
        return store_d1.merge_pages(conn, job_id, old_hash, spec, new_hash, by, msg)
    raise SystemExit("任务库已在 D1，旧 Postgres 路径不支持合并")


def _now(conn):
    return conn.execute("SELECT now()").fetchone()[0]


@_routed
def list_jobs(conn, *, status: list[str] | None = None, book: str | None = None, limit: int = 30,
              mine: str | None = None, book_id: str | None = None) -> list[dict]:
    q = ["SELECT j.*, (SELECT a.worker FROM jobs.attempt a WHERE a.job_id=j.id ORDER BY a.n DESC LIMIT 1) worker"
         " FROM jobs.job j WHERE true"]
    a: list = []
    if status:
        q.append("AND j.status = ANY(%s)")
        a.append(status)
    if book:
        q.append("AND j.book = %s")
        a.append(book)
    if book_id:
        q.append("AND j.book_id = %s")
        a.append(book_id)
    if mine:
        q.append("AND j.submitted_by = %s")
        a.append(mine)
    q.append("ORDER BY (j.status='running') DESC, (j.status='queued') DESC,"
             " CASE WHEN j.status='queued' THEN j.priority END, CASE WHEN j.status='queued' THEN j.id END, j.id DESC LIMIT %s")
    a.append(limit)
    return _rows(conn.execute(" ".join(q), a))


@_routed
def why_unclaimable(conn, job_id: int) -> list[str]:
    """指定单号领不到时，逐条说没过的条件（旧 Postgres 库已删，这里不实现）。"""
    return []


@_routed
def get(conn, job_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM jobs.job WHERE id=%s", (job_id,)))


@_routed
def detail(conn, job_id: int) -> dict | None:
    j = get(conn, job_id)
    if j is None:
        return None
    j["attempts_rows"] = _rows(conn.execute("SELECT * FROM jobs.attempt WHERE job_id=%s ORDER BY n", (job_id,)))
    j["events"] = _rows(conn.execute("SELECT * FROM jobs.event WHERE job_id=%s ORDER BY id", (job_id,)))
    j["results"] = _rows(conn.execute("SELECT * FROM jobs.result WHERE job_id=%s ORDER BY id", (job_id,)))
    return j


@_routed
def results(conn, job_id: int, kind: str | None = None) -> list[dict]:
    q, a = "SELECT * FROM jobs.result WHERE job_id=%s", [job_id]
    if kind:
        q += " AND kind=%s"
        a.append(kind)
    return _rows(conn.execute(q + " ORDER BY id", a))


@_routed
def cancel(conn, job_id: int, by: str) -> str:
    """排队、blocked 的直接取消；在跑的置 cancel_requested，执行方下次心跳时停掉子进程。"""
    with conn.transaction():
        j = _one(conn.execute("SELECT status FROM jobs.job WHERE id=%s FOR UPDATE", (job_id,)))
        if j is None:
            return "没有这条"
        if j["status"] in ("queued", "blocked"):     # blocked：依赖没成功、等人处理的单也能撤（11-26 CV0 撤 60ec7603 单）
            conn.execute("UPDATE jobs.job SET status='cancelled', finished_at=now(), updated_at=now() WHERE id=%s",
                         (job_id,))
            _event(conn, job_id, None, "cancel", f"{by} 取消（还没开跑）")
            return "已取消"
        if j["status"] == "running":
            conn.execute("UPDATE jobs.job SET cancel_requested=true, updated_at=now() WHERE id=%s", (job_id,))
            _event(conn, job_id, None, "cancel", f"{by} 要求停下")
            return "已要求停下（执行方一分钟内停）"
        return f"已是 {j['status']}，不用取消"


@_routed
def bump(conn, job_id: int, priority: int, by: str) -> bool:
    with conn.transaction():
        r = conn.execute("UPDATE jobs.job SET priority=%s, updated_at=now() WHERE id=%s AND status='queued'",
                         (priority, job_id))
        if r.rowcount:
            _event(conn, job_id, None, "bump", f"{by} 把优先级改成 {priority}（越小越先）")
        return bool(r.rowcount)


@_routed
def set_manager_min(conn, job_id: int, ver: str, n: int, by: str) -> bool:
    """改排队单的最低 manager 版本（只有 D1 路径）。"""
    if _d1(conn):
        from . import store_d1
        return store_d1.set_manager_min(conn, job_id, ver, n, by)
    raise SystemExit("任务库已在 D1，旧 Postgres 路径不支持改最低版本")


@_routed
def retry(conn, job_id: int, by: str) -> bool:
    """失败／blocked／取消的单重新排队（同一条，attempts 清零）。"""
    with conn.transaction():
        r = conn.execute(
            "UPDATE jobs.job SET status='queued', attempts=0, error=NULL, stage=NULL, progress=NULL,"
            " cancel_requested=false, finished_at=NULL, run_after=NULL, updated_at=now()"
            " WHERE id=%s AND status IN ('failed','blocked','cancelled')", (job_id,))
        if r.rowcount:
            _event(conn, job_id, None, "retry", f"{by} 重新排队")
        return bool(r.rowcount)


# ── 执行方 ────────────────────────────────────────────────────────────────

@_routed
def reclaim_own(conn, worker: str, *, session: str | None = None, free: int | None = None) -> list[tuple[int, str]]:
    """执行方上线时收回自己旧进程没收尾的领单（只 D1 实现，见 store_d1.reclaim_own）。"""
    return []


def reap(conn) -> list[tuple[int, str]]:
    """租约过期的 attempt 记 lost，任务退回排队（次数用完记 failed）；依赖失败的排队单记 blocked。"""
    if _d1(conn):
        from . import store_d1
        return store_d1.reap(conn)
    out: list[tuple[int, str]] = []
    with conn.transaction():
        lost = _rows(conn.execute(
            "UPDATE jobs.attempt SET finished_at=now(), outcome='lost' WHERE finished_at IS NULL"
            " AND lease_until < now() RETURNING id, job_id, worker"))
        for a in lost:
            j = _one(conn.execute("SELECT attempts, max_attempts, status, cancel_requested FROM jobs.job"
                                  " WHERE id=%s FOR UPDATE", (a["job_id"],)))
            if j is None or j["status"] != "running":
                continue
            if j.get("cancel_requested"):      # 已有人要求停下：失联就记取消，不退回排队
                conn.execute("UPDATE jobs.job SET status='cancelled', finished_at=now(), updated_at=now(),"
                             " error='有人要求停下（执行会话失联，租约过期后记取消）' WHERE id=%s", (a["job_id"],))
                out.append((a["job_id"], "cancelled"))
                _event(conn, a["job_id"], a["id"], "reap", f"{a['worker']} 失联，已有人要求停下，记取消", level="warn")
                continue
            n_lost = _one(conn.execute("SELECT count(*) AS n FROM jobs.attempt WHERE job_id=%s AND outcome='lost'",
                                       (a["job_id"],)))["n"]
            if lost_exhausted(j["attempts"], j["max_attempts"], n_lost):
                conn.execute("UPDATE jobs.job SET status='failed', finished_at=now(), updated_at=now(),"
                             " error=%s WHERE id=%s",
                             (f"执行会话失联 {j['attempts']} 次（租约过期）", a["job_id"]))
                out.append((a["job_id"], "failed"))
            else:
                conn.execute("UPDATE jobs.job SET status='queued', stage=NULL, updated_at=now() WHERE id=%s",
                             (a["job_id"],))
                out.append((a["job_id"], "queued"))
            _event(conn, a["job_id"], a["id"], "reap", f"{a['worker']} 失联，租约过期，退回排队"
                   if out[-1][1] == "queued" else f"{a['worker']} 失联，次数用完", level="warn")
        dead = _rows(conn.execute(
            "UPDATE jobs.job j SET status='blocked', finished_at=now(), updated_at=now(),"
            " error=(SELECT '依赖 ' || string_agg('#' || d.id || '（' || d.status || '）', '、') || ' 没成功，不跑'"
            " FROM jobs.job d WHERE d.id = ANY(j.depends_on) AND d.status IN ('failed','blocked','cancelled'))"
            " WHERE j.status='queued' AND EXISTS (SELECT 1 FROM jobs.job d"
            " WHERE d.id = ANY(j.depends_on) AND d.status IN ('failed','blocked','cancelled')) RETURNING id"))
        for d in dead:
            _event(conn, d["id"], None, "reap", "依赖的任务没成功，不跑", level="warn")
            out.append((d["id"], "blocked"))
    return out


_CLAIM = """
WITH c AS (
  SELECT j.id FROM jobs.job j
  WHERE j.status = 'queued'
    AND NOT EXISTS (SELECT 1 FROM jobs.job d WHERE d.id = ANY(j.depends_on) AND d.status <> 'succeeded')
    AND (j.book IS NULL OR NOT EXISTS (SELECT 1 FROM jobs.job r WHERE r.book = j.book
         AND coalesce(r.book_id, '') = coalesce(j.book_id, '') AND r.status = 'running'))
    AND (%(kinds)s::text[] IS NULL OR j.kind = ANY(%(kinds)s))
    AND (%(skip)s::text[] IS NULL OR coalesce(j.book_id, %(dbk)s) <> ALL(%(skip)s))
    AND (%(only)s::bigint IS NULL OR j.id = %(only)s)
    AND (j.run_after IS NULL OR j.run_after <= now() OR %(only)s::bigint IS NOT NULL)
    AND coalesce((j.spec->>'manager_min_n')::bigint, 0) <= %(mv)s
    AND coalesce((j.spec->>'manager_max_n')::bigint, 999999999999) >= %(mv)s
  ORDER BY j.priority,
    -- 失联被收回的单同优先级里先领（原本已在跑，created_at 不变会排到更早交的整批单后面，史記 r72／r79 重领等 44–50 分）
    EXISTS (SELECT 1 FROM jobs.attempt l WHERE l.job_id = j.id AND l.outcome = 'lost') DESC,
    EXISTS (SELECT 1 FROM jobs.attempt f WHERE f.job_id = j.id AND f.worker = %(who)s AND f.outcome = 'failed'),
    (%(aff)s::text IS NOT NULL AND coalesce(j.book_id, %(dbk)s) IS NOT DISTINCT FROM %(aff)s   -- 同书优先有年龄上限，见 store_d1
     AND j.created_at <= (SELECT min(q.created_at) + interval '30 minutes' FROM jobs.job q
          WHERE q.status = 'queued' AND q.priority = j.priority AND cardinality(q.depends_on) = 0
            AND (q.run_after IS NULL OR q.run_after <= now()))) DESC NULLS LAST, j.created_at, j.id
  FOR UPDATE SKIP LOCKED LIMIT 1)
UPDATE jobs.job j SET status = 'running', attempts = j.attempts + 1, started_at = coalesce(j.started_at, now()),
  stage = 'claimed', progress = NULL, error = NULL, run_after = NULL, updated_at = now()
FROM c WHERE j.id = c.id RETURNING j.*
"""


def claim(conn, worker: str, *, session: str | None = None, affinity: str | None = None,
          kinds: list[str] | None = None, only: int | None = None, seen: dict | None = None,
          reap_too: bool = False, skip_books: list[str] | None = None) -> tuple[dict, dict] | None:
    """领一条可跑的单，返回 (job, attempt)；没有就 None。

    ``reap_too``：先收回过期领单；``seen``（worker_seen 的参数，不含 state／job_id）：领完顺手报到，
    领到记 busy＋单号、没领到记 idle。D1 上这三件并成一次请求（见 store_d1.claim）。"""
    if _d1(conn):
        from . import store_d1
        return store_d1.claim(conn, worker, session=session, affinity=affinity, kinds=kinds, only=only, seen=seen,
                              reap_too=reap_too, skip_books=skip_books)
    if reap_too:
        reap(conn)
    got = _claim_pg(conn, worker, session=session, affinity=affinity, kinds=kinds, only=only, skip_books=skip_books)
    if seen is not None:
        worker_seen(conn, worker, state="busy" if got else seen.get("state", "idle"), job_id=got and got[0]["id"],
                    **{k: v for k, v in seen.items() if k not in ("state", "job_id")})
    return got


def _default_book_id() -> str:
    from .spec import book_id
    return book_id({}) or ""


def _manager_n() -> int:
    from .spec import version_n
    from .. import __version__
    return version_n(__version__)


def _claim_pg(conn, worker, *, session, affinity, kinds, only, skip_books=None):
    import psycopg
    for _ in range(5):
        try:
            with conn.transaction():
                j = _one(conn.execute(_CLAIM, {"kinds": kinds, "aff": affinity, "only": only, "who": worker,
                                                  "skip": skip_books or None, "dbk": _default_book_id(),
                                                  "mv": _manager_n()}))
                if j is None:
                    return None
                # 领单序号接着这条单历来的最大序号往下排：retry 把 attempts（重试额度）清零，但旧 attempt 还在
                a = _one(conn.execute(
                    "INSERT INTO jobs.attempt (job_id, n, worker, session, host, cv_commit, lease_until)"
                    " SELECT %s, coalesce(max(n), 0) + 1, %s, %s, %s, %s, now() + make_interval(mins => %s)"
                    " FROM jobs.attempt WHERE job_id = %s RETURNING *",
                    (j["id"], worker, session, socket.gethostname(), j["spec"].get("cv"), LEASE_MIN, j["id"])))
                _event(conn, j["id"], a["id"], "claim", f"{worker} 领单（第 {a['n']} 次）")
                return j, a
        except psycopg.errors.UniqueViolation as e:
            if e.diag.constraint_name != "job_one_running_per_book":
                raise
            continue      # 同册被别的执行方同时领走，换一条
    return None


def heartbeat(conn, attempt_id: int, *, stage: str | None = None, progress: str | None = None,
              seen: dict | None = None) -> str:
    """续租，顺手更新阶段与进展。返回要不要停：""＝接着跑；"cancel"＝有人要求停下；
    "lost"＝租约已被 `reap` 收回（会话卡太久或整机暂停后醒来，单已退回排队），旧会话该停但不是谁叫停的。
    ``seen``（worker_seen 的参数，含 name）：租约还在就顺手报到（D1 上同一次请求）。"""
    if _d1(conn):
        from . import store_d1
        return store_d1.heartbeat(conn, attempt_id, stage=stage, progress=progress, seen=seen)
    why = _heartbeat_pg(conn, attempt_id, stage=stage, progress=progress)
    if seen is not None and why != "lost":
        worker_seen(conn, **seen)
    return why


def _heartbeat_pg(conn, attempt_id, *, stage, progress) -> str:
    with conn.transaction():
        r = _one(conn.execute(
            "UPDATE jobs.attempt SET heartbeat_at=now(), lease_until=now() + make_interval(mins => %s)"
            " WHERE id=%s AND finished_at IS NULL RETURNING job_id", (LEASE_MIN, attempt_id)))
        if r is None:
            return "lost"
        j = _one(conn.execute(
            "UPDATE jobs.job SET stage=coalesce(%s, stage), progress=coalesce(%s, progress), updated_at=now()"
            " WHERE id=%s RETURNING cancel_requested", (stage, progress, r["job_id"])))
        return "cancel" if (j and j["cancel_requested"]) else ""


@_routed
def event(conn, job_id: int, attempt_id: int | None, stage: str | None, msg: str, *, level: str = "info",
          secs: float | None = None, data: dict | None = None) -> None:
    with conn.transaction():
        _event(conn, job_id, attempt_id, stage, msg, level=level, secs=secs, data=data)


def _event(conn, job_id, attempt_id, stage, msg, *, level="info", secs=None, data=None) -> None:
    conn.execute("INSERT INTO jobs.event (job_id, attempt_id, stage, level, msg, secs, data)"
                 " VALUES (%s,%s,%s,%s,%s,%s,%s)",
                 (job_id, attempt_id, stage, level, msg[:4000], secs,
                  json.dumps(data, ensure_ascii=False) if data is not None else None))


@_routed
def add_result(conn, job_id: int, attempt_id: int | None, kind: str, name: str, *,
               location: str | None = None, data: dict | None = None) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO jobs.result (job_id, attempt_id, kind, name, location, data)"
                     " VALUES (%s,%s,%s,%s,%s,%s)",
                     (job_id, attempt_id, kind, name, location,
                      json.dumps(data, ensure_ascii=False) if data is not None else None))


@_routed
def finish(conn, job_id: int, attempt_id: int, outcome: str, *, error: str | None = None,
           exit_code: int | None = None, log_tail: str | None = None) -> None:
    """收尾。failed 而次数没用完的，退回排队重试；blocked／cancelled／succeeded 都是终态。

    这次领单若已被 `reap` 收回（租约过期，单已退回排队或被别的执行方领走），执行方是整机暂停后醒来的旧会话：
    它的心跳拿不到租约当成「有人要求停下」，以前在这里把整条单写成 cancelled，把已退回排队／正在别处重跑的单停掉
    （殿本 r12g24d #4991–4995，11-17 03:47，日志只有「有人要求停下」查不到取消人）。现在只记一条事件，不动任务状态。"""
    with conn.transaction():
        prev = _one(conn.execute("SELECT finished_at, outcome FROM jobs.attempt WHERE id=%s FOR UPDATE", (attempt_id,)))
        if prev and prev.get("finished_at") is not None:
            _event(conn, job_id, attempt_id, "finish",
                   f"这次领单已被收回（{prev.get('outcome') or '?'}），旧会话醒来报「{outcome}」不改任务状态"
                   + (f"：{error}" if error else ""), level="warn")
            return
        conn.execute("UPDATE jobs.attempt SET finished_at=now(), outcome=%s, exit_code=%s, log_tail=%s"
                     " WHERE id=%s", (outcome, exit_code, (log_tail or "")[-8000:] or None, attempt_id))
        j = _one(conn.execute("SELECT attempts, max_attempts, error FROM jobs.job WHERE id=%s FOR UPDATE", (job_id,)))
        status = outcome
        same_env = bool(j) and (error or "").startswith("环境：") and j.get("error") == error   # 连续两次同一环境错：停派（12-22 #30776）
        if outcome == "failed" and j and j["attempts"] < j["max_attempts"] and not same_env and (error or "").startswith(("环境：", TRANSIENT)):
            status = "queued"      # 环境类故障（断网、库连不上、拉库超时）换个会话再试；配置或代码错不重试
        transient = bool(error) and error.startswith(TRANSIENT)
        # 退回排队的：普通环境类隔 5×已领次数 分钟再领；瞬时超时随机隔一段，错峰不一起撞回去。都优先让别的执行方领（见 _CLAIM 排序）
        conn.execute(
            "UPDATE jobs.job SET status=%s, error=%s, updated_at=now(), finished_at=CASE WHEN %s='queued'"
            " THEN NULL ELSE now() END, stage=CASE WHEN %s='queued' THEN NULL ELSE stage END,"
            " run_after=CASE WHEN %s='queued' THEN now() + CASE WHEN %s"
            " THEN make_interval(secs => %s + floor(random() * %s))"
            " ELSE make_interval(mins => %s * attempts) END END WHERE id=%s",
            (status, error, status, status, status, transient, TRANSIENT_DELAY_S[0],
             TRANSIENT_DELAY_S[1] - TRANSIENT_DELAY_S[0], RETRY_BACKOFF_MIN, job_id))
        _event(conn, job_id, attempt_id, "finish", {"succeeded": "完成", "failed": "失败", "blocked": "拦下（检查没过）",
                                                     "cancelled": "已停", "queued": "失败，退回排队重试"}[status]
               + (f"：{error}" if error else ""), level="info" if status == "succeeded" else "warn")


_TERMINAL = ("succeeded", "failed", "blocked", "cancelled")


@_routed
def notify_due(conn) -> list[dict]:
    """认领「该通知」的提交人：某人名下已没有排队／在跑的单，且有终态单还没通知过。
    一批单全跑完才通知一次（按人归并）；认领即标 notified_at，并发的执行方只有一个拿得到。
    返回 [{by, jobs:[{id, kind, book, status, error}...]}]。"""
    with conn.transaction():
        rows = _rows(conn.execute(
            "WITH due AS (SELECT submitted_by FROM jobs.job GROUP BY submitted_by"
            " HAVING bool_or(status = ANY(%s) AND notified_at IS NULL)"
            " AND NOT bool_or(status IN ('queued', 'running')))"
            " UPDATE jobs.job j SET notified_at = now() FROM due"
            " WHERE j.submitted_by = due.submitted_by AND j.status = ANY(%s) AND j.notified_at IS NULL"
            " RETURNING j.id, j.kind, j.book, j.status, j.error, j.submitted_by, j.spec->>'why' AS why",
            (list(_TERMINAL), list(_TERMINAL))))
    by: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: r["id"]):
        by.setdefault(r["submitted_by"], []).append(r)
    return [{"by": k, "jobs": v} for k, v in by.items()]


@_routed
def notify_undo(conn, job_ids: list[int]) -> None:
    """发送失败：把认领退回去，下一次有单收尾时再试。"""
    conn.execute("UPDATE jobs.job SET notified_at = NULL WHERE id = ANY(%s)", (job_ids,))


@_routed
def worker_seen(conn, name: str, *, state: str, session: str | None = None, job_id: int | None = None,
                runner: str | None = None, done: int | None = None, started: bool = False,
                note: str | None = None) -> None:
    """执行方报到／心跳：started=True 是刚起（重置开始时间）；state 为 idle／busy／stopped。"""
    with conn.transaction():
        conn.execute(
            "INSERT INTO jobs.worker (name, session, host, runner, state, job_id, done, note) VALUES"
            " (%s,%s,%s,%s,%s,%s,coalesce(%s,0),%s) ON CONFLICT (name) DO UPDATE SET"
            " session=coalesce(EXCLUDED.session, jobs.worker.session), host=EXCLUDED.host,"
            " runner=coalesce(EXCLUDED.runner, jobs.worker.runner), state=EXCLUDED.state, job_id=EXCLUDED.job_id,"
            " done=coalesce(%s, jobs.worker.done), note=coalesce(EXCLUDED.note, jobs.worker.note), seen_at=now(),"
            " started_at=CASE WHEN %s THEN now() ELSE jobs.worker.started_at END",
            (name, session, socket.gethostname(), runner, state, job_id, done, note, done, started))


@_routed
def workers(conn, minutes: int = 5) -> list[dict]:
    """登记过的执行方，带是否在线（近 minutes 分钟内报到过，且没说已停）。库还没升到有 worker 表时返回空。"""
    import psycopg
    try:
        with conn.transaction():
            return _rows(conn.execute(
                "SELECT w.*, (w.state <> 'stopped' AND w.seen_at > now() - make_interval(mins => %s)) AS online"
                " FROM jobs.worker w ORDER BY online DESC, w.seen_at DESC", (minutes,)))
    except psycopg.errors.UndefinedTable:
        return []


@_routed
def live_workers(conn, minutes: int = 3) -> list[dict]:
    """近几分钟有心跳的执行方（在跑单的）。"""
    return _rows(conn.execute(
        "SELECT a.worker, a.session, a.job_id, a.heartbeat_at FROM jobs.attempt a WHERE a.finished_at IS NULL"
        " AND a.heartbeat_at > now() - make_interval(mins => %s) ORDER BY a.heartbeat_at DESC", (minutes,)))


@_routed
def queue_depth(conn) -> int:
    return conn.execute("SELECT count(*) FROM jobs.job WHERE status='queued'").fetchone()[0]


# ── 机器注册表 machine（D1 才有；实现在 store_d1）────────────────────────────

@_routed
def machine_register(conn, m: dict) -> str:
    raise SystemExit("machine 表只在 D1 任务库（databases.toml 的 [jobs]）")


@_routed
def machine_report(conn, m: dict) -> None:
    raise SystemExit("machine 表只在 D1 任务库（databases.toml 的 [jobs]）")


@_routed
def machine_ls(conn, minutes: int = 5) -> list[dict]:
    raise SystemExit("machine 表只在 D1 任务库（databases.toml 的 [jobs]）")


@_routed
def machine_show(conn, mid: str) -> dict | None:
    raise SystemExit("machine 表只在 D1 任务库（databases.toml 的 [jobs]）")


@_routed
def machine_set(conn, mid: str, *, pool: str | None = None, note: str | None = None,
                enabled: int | None = None) -> bool:
    raise SystemExit("machine 表只在 D1 任务库（databases.toml 的 [jobs]）")


@_routed
def machine_unbackoff(conn, mid: str) -> bool:
    raise SystemExit("machine 表只在 D1 任务库（databases.toml 的 [jobs]）")
