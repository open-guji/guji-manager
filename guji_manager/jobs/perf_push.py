"""把本机跑批耗时记录（`core/perf.py` 写的 `perf/<册>/<run_id>.jsonl`）推到任务库。

只推任务库（美国机 Postgres 或 D1 guji-jobs，看 databases.toml ``[jobs]``；`store.enabled()`）：连不上就什么也不做，
不往中心库写（Sheldon 11-03 定）。每次运行只推 run 一行＋每步一行（含最慢 20 页），
约 15 KB；每页明细留在本机文件里。

表 `jobs.perf_run`／`jobs.perf_step`（与任务库同库同 schema，`jobs_rw` 是属主，`CREATE … IF NOT EXISTS` 幂等）。
推过的文件旁边写 `<run_id>.pushed`，`guji perf push` 补推时跳过；重复推是幂等的（主键 run_id／(run_id, step)）。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..pipeline_ref import norm_pipeline

DDL = """
CREATE TABLE IF NOT EXISTS jobs.perf_run (
  run_id      text PRIMARY KEY,
  grp         text,
  book        text NOT NULL,
  book_id     text,
  pipeline    text,
  steps       text[],
  n_pages     integer,
  jobs        integer,
  force       boolean,
  job_id      bigint,
  cv_version  text,
  cv_commit   text,
  host        text,
  machine     jsonb,
  argv        jsonb,
  started_at  timestamptz,
  finished_at timestamptz,
  wall_s      real,
  stopped     boolean,
  pushed_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS perf_run_started ON jobs.perf_run (started_at DESC);
CREATE INDEX IF NOT EXISTS perf_run_book ON jobs.perf_run (book, started_at DESC);
CREATE INDEX IF NOT EXISTS perf_run_job ON jobs.perf_run (job_id) WHERE job_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS jobs.perf_step (
  run_id       text NOT NULL REFERENCES jobs.perf_run (run_id) ON DELETE CASCADE,
  step         text NOT NULL,
  pages        integer, ok integer, skipped integer, failed integer, jobs integer,
  wall_s       real, compute_s real, p50_s real, p90_s real, max_s real, parallel_eff real,
  cpu_s        real, child_cpu_s real, peak_rss_mb integer,
  overhead     jsonb, spans jsonb, counts jsonb, slowest jsonb,
  PRIMARY KEY (run_id, step)
);
CREATE INDEX IF NOT EXISTS perf_step_step ON jobs.perf_step (step);
"""

_STEP_COLS = ("pages", "ok", "skipped", "failed", "jobs", "wall_s", "compute_s", "p50_s", "p90_s", "max_s",
              "parallel_eff", "cpu_s", "child_cpu_s", "peak_rss_mb")
_STEP_JSON = ("overhead", "spans", "counts", "slowest")
_ready = False


def enabled() -> bool:
    """连得上任务库才推。**跑测试时不推**（11-25 查到 cv／manager 测试里的合成步 t_step_a 等推进了正式库）：
    pytest 进程里有 ``PYTEST_CURRENT_TEST``；真要在测试里推，设 ``GUJI_PERF_PUSH_IN_TESTS=1``。"""
    import os
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("GUJI_PERF_PUSH_IN_TESTS"):
        return False
    from .._cv import jobs_store as S
    return S.enabled()


def _ts(x):
    return datetime.fromtimestamp(x, tz=timezone.utc) if x else None


def _book_id(run: dict) -> str | None:
    """书 ID：先认工作区 workspace.yaml 的 id，没有再取目录名 `<书ID>-…` 的前段，取不到回 None。"""
    import os
    from ..review.pending_items import text_id_of_ws
    ws = os.environ.get("GUJI_WORKSPACE") or ""
    head = text_id_of_ws(ws) if ws else ""
    return head if len(head) == 10 else None


def rows(path: Path) -> tuple[dict, list[dict]]:
    """perf 文件 → (perf_run 行, perf_step 行列表)。"""
    from .._cv import core_perf as perf
    r = perf.load(path)
    run, end = r["run"], r["end"] or {}
    if run is None:
        raise ValueError(f"{path} 没有 run 行")
    m = run.get("machine") or {}
    host = m.get("host")
    if m.get("container"):
        host = f"{host}:{m['container'][:8]}"
    job = run.get("job_id")
    head = {"run_id": run["run_id"], "grp": run.get("group"), "book": run["book"], "book_id": _book_id(run),
            "pipeline": norm_pipeline(run.get("pipeline"), run.get("layout")), "steps": run.get("steps"), "n_pages": run.get("n_pages"),
            "jobs": run.get("jobs"), "force": run.get("force"),
            "job_id": int(job) if job and str(job).isdigit() else None,
            "cv_version": run.get("cv_version"), "cv_commit": run.get("cv_commit"), "host": host,
            "machine": json.dumps(m, ensure_ascii=False), "argv": json.dumps(run.get("argv"), ensure_ascii=False),
            "started_at": _ts(run.get("started_at")), "finished_at": _ts(end.get("finished_at")),
            "wall_s": end.get("wall_s"), "stopped": end.get("stopped") if end else None}
    steps = []
    for s in r["steps"]:
        row = {"run_id": run["run_id"], "step": s["step"]}
        row.update({k: s.get(k) for k in _STEP_COLS})
        row.update({k: json.dumps(s[k], ensure_ascii=False) if s.get(k) is not None else None for k in _STEP_JSON})
        steps.append(row)
    return head, steps


def push_file(path: Path, conn=None) -> bool:
    """推一份；连不上任务库回 False。推完在旁边写 .pushed。"""
    if not enabled():
        return False
    path = Path(path)
    head, steps = rows(path)
    own = conn is None
    if own:
        from .._cv import jobs_store_connect as connect
        conn = connect()
    try:
        if getattr(conn, "is_d1", False):
            _push_d1(conn, head, steps)
        else:
            _push_pg(conn, head, steps)
    finally:
        if own:
            conn.close()
    path.with_suffix(".pushed").write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    return True


def _push_d1(conn, head: dict, steps: list[dict]) -> None:
    """D1：表在 schema_d1.sql 里建好，一批原子写。"""
    from .d1 import NOW
    cols = list(head)
    stmts = [(f"INSERT INTO perf_run ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
              " ON CONFLICT (run_id) DO UPDATE SET finished_at = excluded.finished_at, wall_s = excluded.wall_s,"
              f" stopped = excluded.stopped, pushed_at = {NOW}", [head[c] for c in cols])]
    for st in steps:
        cols = list(st)
        upd = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in ("run_id", "step"))
        stmts.append((f"INSERT INTO perf_step ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
                      f" ON CONFLICT (run_id, step) DO UPDATE SET {upd}", [st[c] for c in cols]))
    conn.batch(stmts)


def _push_pg(conn, head: dict, steps: list[dict]) -> None:
    global _ready
    with conn.transaction():
        if not _ready:
            conn.execute(DDL)
            _ready = True
        cols = list(head)
        conn.execute(
            f"INSERT INTO jobs.perf_run ({', '.join(cols)}) VALUES ({', '.join('%(' + c + ')s' for c in cols)}) "
            "ON CONFLICT (run_id) DO UPDATE SET finished_at = EXCLUDED.finished_at, wall_s = EXCLUDED.wall_s, "
            "stopped = EXCLUDED.stopped, pushed_at = now()", head)
        for s in steps:
            cols = list(s)
            upd = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("run_id", "step"))
            conn.execute(
                f"INSERT INTO jobs.perf_step ({', '.join(cols)}) VALUES ({', '.join('%(' + c + ')s' for c in cols)}) "
                f"ON CONFLICT (run_id, step) DO UPDATE SET {upd}", s)


def sink(path: Path) -> None:
    """`core.perf.add_sink` 用：一次运行写完就推（推不上由 perf 打一行警告）。"""
    push_file(path)


def pending(root: Path, book: str | None = None) -> list[Path]:
    """还没推过的 perf 文件，从旧到新（中断的运行没有 end 行，也照推，墙钟记空）。"""
    root = Path(root)
    files = sorted((root / book).glob("*.jsonl") if book else root.glob("*/*.jsonl"))
    return [f for f in files if not f.with_suffix(".pushed").exists()]


def push_pending(root: Path, book: str | None = None) -> tuple[int, int]:
    """补推；返回 (推了几份, 失败几份)。一条连接推完。"""
    if not enabled():
        raise SystemExit("连不上任务库（没有令牌，见 databases.toml [jobs]）：耗时记录只推任务库")
    from .._cv import jobs_store_connect as connect
    files = pending(root, book)
    if not files:
        return 0, 0
    conn = connect()
    ok = bad = 0
    try:
        for f in files:
            try:
                push_file(f, conn)
                ok += 1
            except ValueError:
                bad += 1
    finally:
        conn.close()
    return ok, bad


def remote_top(days: float = 7, book: str | None = None, by: str | None = None) -> list[dict]:
    """在库里按步聚合好再回（几 KB）：近 `days` 天各步墙钟合计、跑页、每页中位（按页数加权）、最慢页。
    `by`＝host／cv_version／book 时再按它拆（行里多一列 `grp_key`）。"""
    from .._cv import jobs_store_connect as connect
    if by not in (None, "host", "cv_version", "book"):
        raise ValueError(f"by 只能是 host／cv_version／book：{by}")
    extra_sel = f", r.{by} AS grp_key" if by else ""
    extra_grp = f", r.{by}" if by else ""
    where = "AND r.book = %(book)s" if book else ""
    sql = f"""
      SELECT s.step{extra_sel}, count(*) AS runs,
             sum(coalesce(s.ok, 0) + coalesce(s.failed, 0)) AS pages_run, sum(coalesce(s.skipped, 0)) AS skipped,
             round(sum(s.wall_s)::numeric, 1) AS wall_s, round(sum(s.compute_s)::numeric, 1) AS compute_s,
             round((sum(s.p50_s * s.ok) / nullif(sum(s.ok), 0))::numeric, 3) AS p50_s,
             round(max(s.max_s)::numeric, 2) AS max_s
        FROM jobs.perf_step s JOIN jobs.perf_run r USING (run_id)
       WHERE r.started_at >= now() - make_interval(secs => %(secs)s) {where}
       GROUP BY s.step{extra_grp} ORDER BY sum(s.wall_s) DESC NULLS LAST"""
    c = connect()
    if getattr(c, "is_d1", False):
        try:
            return c.q(f"""
              SELECT s.step{extra_sel}, count(*) AS runs,
                     sum(coalesce(s.ok, 0) + coalesce(s.failed, 0)) AS pages_run, sum(coalesce(s.skipped, 0)) AS skipped,
                     round(sum(s.wall_s), 1) AS wall_s, round(sum(s.compute_s), 1) AS compute_s,
                     round(sum(s.p50_s * s.ok) / nullif(sum(s.ok), 0), 3) AS p50_s, round(max(s.max_s), 2) AS max_s
                FROM perf_step s JOIN perf_run r USING (run_id)
               WHERE r.started_at >= strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-' || ? || ' seconds')
                 {"AND r.book = ?" if book else ""}
               GROUP BY s.step{extra_grp} ORDER BY sum(s.wall_s) IS NULL, sum(s.wall_s) DESC""",
                       [int(days * 86400)] + ([book] if book else []))
        finally:
            c.close()
    try:
        cur = c.execute(sql, {"secs": days * 86400, "book": book})
        names = [d.name for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        c.close()


def remote_job(job_id: int) -> list[dict]:
    """一条任务单的各次运行与各步（单号由执行方经 GUJI_JOB_ID 带上）。"""
    from .._cv import jobs_store_connect as connect
    c = connect()
    try:
        cur = c.execute("""
          SELECT r.run_id, r.book, r.host, r.cv_version, r.started_at, r.wall_s AS run_wall_s,
                 s.step, s.ok, s.skipped, s.failed, s.wall_s, s.p50_s, s.max_s, s.overhead, s.slowest
            FROM jobs.perf_run r LEFT JOIN jobs.perf_step s USING (run_id)
           WHERE r.job_id = %s ORDER BY r.started_at, s.wall_s DESC""", (job_id,))
        names = [d.name for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        c.close()


def _event_floor_id(c, secs: float) -> int:
    """D1：event 表（60 万行级）里 `at >= 现在-secs` 的最小主键 id。event 只有 (job_id, id) 索引，按时间过滤会整表扫（12-28 D1 CPU 超限）；
    id 随时间单调增，对主键二分点查（约 20 次、每次读一行），再用 `e.id >= 该值` 把后面的时间过滤限在尾段。"""
    import datetime as dt
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=secs)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    top = c.q("SELECT id FROM event ORDER BY id DESC LIMIT 1")
    if not top:
        return 0
    lo, hi = 0, int(top[0]["id"])
    while lo < hi:
        mid = (lo + hi) // 2
        r = c.q("SELECT id, at FROM event WHERE id >= ? ORDER BY id LIMIT 1", [mid])
        if not r:
            hi = mid
            continue
        if str(r[0]["at"]) >= cut:
            hi = mid
        else:
            lo = int(r[0]["id"]) + 1
    return lo


def remote_phases(days: float = 7, book: str | None = None) -> list[dict]:
    """任务单各阶段（执行方 `jobs/runner.py` 记进 `event` 的 prep／run／push／uid／recheck…，带 `secs` 的那条）近 `days` 天合计。
    `run` 阶段就是跑 cv 管线（明细在 perf_step）；其余阶段在 Engine 外面，perf 文件里没有，只能从这里看。"""
    from .._cv import jobs_store_connect as connect
    c = connect()
    try:
        if getattr(c, "is_d1", False):
            return c.q(f"""
              SELECT e.stage, count(*) AS n, round(sum(e.secs), 1) AS secs,
                     round(avg(e.secs), 1) AS avg_s, round(max(e.secs), 1) AS max_s
                FROM event e {"JOIN job j ON j.id = e.job_id" if book else ""}
               WHERE e.id >= ? AND e.secs IS NOT NULL AND e.at >= strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-' || ? || ' seconds')
                 {"AND j.book = ?" if book else ""}
               GROUP BY e.stage ORDER BY sum(e.secs) DESC""", [_event_floor_id(c, days * 86400), int(days * 86400)] + ([book] if book else []))
        cur = c.execute(f"""
          SELECT e.stage, count(*) AS n, round(sum(e.secs)::numeric, 1) AS secs,
                 round(avg(e.secs)::numeric, 1) AS avg_s, round(max(e.secs)::numeric, 1) AS max_s
            FROM jobs.event e {"JOIN jobs.job j ON j.id = e.job_id" if book else ""}
           WHERE e.secs IS NOT NULL AND e.at >= now() - make_interval(secs => %(secs)s)
             {"AND j.book = %(book)s" if book else ""}
           GROUP BY e.stage ORDER BY sum(e.secs) DESC""", {"secs": days * 86400, "book": book})
        names = [d.name for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        c.close()


def remote_spans(days: float = 7, step: str | None = None, book: str | None = None) -> dict[str, dict]:
    """近 `days` 天各步的分段合计：{步: {"ok": 页数, "compute_s": 计算秒, "spans": {分段: 墙钟秒}}}。
    分段 JSON 在库里不好聚合，取回来在本机加（每次运行一行，一周几千行、几 MB）。"""
    from .._cv import jobs_store_connect as connect
    c = connect()
    try:
        if getattr(c, "is_d1", False):
            rows = c.q(f"""
              SELECT s.step, s.ok, s.compute_s, s.spans FROM perf_step s JOIN perf_run r USING (run_id)
               WHERE s.spans IS NOT NULL AND r.started_at >= strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-' || ? || ' seconds')
                 {"AND s.step = ?" if step else ""} {"AND r.book = ?" if book else ""}""",
                       [int(days * 86400)] + ([step] if step else []) + ([book] if book else []))
        else:
            cur = c.execute(f"""
              SELECT s.step, s.ok, s.compute_s, s.spans FROM jobs.perf_step s JOIN jobs.perf_run r USING (run_id)
               WHERE s.spans IS NOT NULL AND r.started_at >= now() - make_interval(secs => %(secs)s)
                 {"AND s.step = %(step)s" if step else ""} {"AND r.book = %(book)s" if book else ""}""",
                            {"secs": days * 86400, "step": step, "book": book})
            names = [d.name for d in cur.description]
            rows = [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        c.close()
    out: dict[str, dict] = {}
    for r in rows:
        a = out.setdefault(r["step"], {"ok": 0, "compute_s": 0.0, "spans": {}})
        a["ok"] += r["ok"] or 0
        a["compute_s"] += float(r["compute_s"] or 0)
        sp = r["spans"]
        if isinstance(sp, str):
            sp = json.loads(sp)
        for k, v in (sp or {}).items():
            a["spans"][k] = a["spans"].get(k, 0.0) + float(v[1])
    return out


def remote_prep_parts(days: float = 7, book: str | None = None) -> list[dict]:
    """准备（prep）各段近 `days` 天合计：执行方从准备脚本「== 准备耗时」段解析、记在事件 `data.prep_parts` 里
    （`runner.prep_parts`，11-25 起）。→ [{"part", "n", "secs"}]，按秒从大到小。"""
    from .._cv import jobs_store_connect as connect
    c = connect()
    try:
        if getattr(c, "is_d1", False):
            return c.q(f"""
              SELECT p.key AS part, count(*) AS n, sum(p.value) AS secs
                FROM event e {"JOIN job j ON j.id = e.job_id" if book else ""}, json_each(e.data, '$.prep_parts') p
               WHERE e.id >= ? AND e.stage = 'prep' AND e.data LIKE '%prep_parts%'
                 AND e.at >= strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-' || ? || ' seconds')
                 {"AND j.book = ?" if book else ""}
               GROUP BY p.key ORDER BY sum(p.value) DESC""", [_event_floor_id(c, days * 86400), int(days * 86400)] + ([book] if book else []))
        cur = c.execute(f"""
          SELECT p.key AS part, count(*) AS n, sum(p.value::numeric) AS secs
            FROM jobs.event e {"JOIN jobs.job j ON j.id = e.job_id" if book else ""},
                 jsonb_each_text(e.data -> 'prep_parts') p
           WHERE e.stage = 'prep' AND e.data ? 'prep_parts' AND e.at >= now() - make_interval(secs => %(secs)s)
             {"AND j.book = %(book)s" if book else ""}
           GROUP BY p.key ORDER BY sum(p.value::numeric) DESC""", {"secs": days * 86400, "book": book})
        names = [d.name for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        c.close()
