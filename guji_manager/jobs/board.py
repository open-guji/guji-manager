"""任务看板：把任务库里在跑、排队、最近结束的任务整理成一张表，写进中心库 `progress.metric`（栏目 jobs）。

网站后台「文本整理 → 重跑任务」读的就是这一条（`detail.table` 画成可排序的表，见 kaiyuanguji-web
`docs/text-progress.md` 2.2）；网站同步任务把 `progress` 搬进后台，所以这里只管写，不碰网站。
执行方领单、收尾、心跳，空闲时每 5 分钟也写一次（节流）（`publish(db, force=False)` 带节流）；`guji job board` 手动写或只看。

预计完成＝这一条的本次开跑时间＋「同类已成功任务（同种类、同起止步、同页范围类别）最近 30 条的耗时中位数」；
没有同类样本就不估（显示 —），超出中位数的显示「已超预估」。排队的显示前面还有几条。
"""
from __future__ import annotations

import json
import statistics
import os
import time
from zoneinfo import ZoneInfo

from .._cv import jobs_spec as SP

SECTION, KEY, WRITER = "jobs", "board", "任务库"
RECENT = 40                 # 表里留最近结束的几条
FORCE_MIN_AGE_S = 30.0       # force 发布时快照比这还新就不重发（常数，不设开关）
_MIN_GAP_S = 300            # 节流：本进程两次写之间至少隔这么久（force 不受限）。12-06 Cloudflare 用量：由 120 放到 300，多个执行方心跳各写一次，看板读写都不用那么勤
_last = 0.0
_central = None             # 看板写中心库 progress（D1，经 Worker），与任务库分开连

_STATUS = {"running": "在跑", "queued": "排队", "succeeded": "完成", "failed": "失败", "blocked": "拦下",
           "cancelled": "已取消"}


def _la(t) -> str:
    return t.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%m-%d %H:%M") if t else "—"


def _mins(sec: float) -> str:
    m = int(sec // 60)
    return f"{m // 60}小时{m % 60:02d}分" if m >= 60 else f"{m}分"


def _kind(j: dict) -> tuple:
    """同类任务的键：种类、起止步、全册还是部分页。"""
    sp = j["spec"]
    st = sp.get("steps") or {}
    return (j["kind"], st.get("from"), st.get("to"), sp.get("pages") == "all")


# 书的简称（只写作品名，不带版本）。没登记的退回进度表里的书名，再不行才显示 ID
BOOK_NAMES = {"96mid1ogzk": "四库全书总目", "988g3f0wsu": "史记", "995ejelvk0": "全唐文",
              "988g7gsqhd": "北行日录", "998a1ukohs": "幼学须知"}


def _book_name(bid, titles: dict) -> str:
    if not bid:
        return "—"
    return BOOK_NAMES.get(bid) or (titles.get(bid) or "")[:10] or bid


def _short(v, n=14) -> str:
    v = str(v)
    return v if len(v) <= n else v[:n] + "…"


def _config(j: dict) -> str:
    """简略配置：cv 取前 7 位；起止步、页范围只写不是默认（头→尾、全册）的部分；长值截短。"""
    sp = j["spec"]
    if j["kind"] in ("command", "eval"):
        return _short(SP.summary(sp), 60)
    st = sp["steps"]
    bits = [f"cv {str(sp['cv_ref'])[:7]}"]
    if st["from"] or st["to"]:
        bits.append(f"{st['from'] or '头'}→{st['to'] or '尾'}")
    if sp["pages"] != "all":
        bits.append(f"页 {_short(sp['pages'], 16)}")
    bits += [f"{k}={_short(v)}" for k, v in (sp.get("book_overrides") or {}).items()]
    if sp.get("force"):
        bits.append("强制")
    c = sp.get("compare_to")
    if c:
        bits.append(f"比 {'#' + str(c['job']) if isinstance(c, dict) else _short(c)}")
    return " · ".join(bits)


def build(conn) -> dict:
    """读任务库，整理成 `detail.table`（列定义＋行）。"""
    from .._cv import jobs_store as S
    if getattr(conn, "is_d1", False):
        jobs, done_rows, now = _read_d1(conn)
    else:
        jobs, done_rows, now = _read_pg(conn, S)
    return _table(conn, S, jobs, done_rows, now)


def _read_d1(conn):
    """D1 写法：没有 LATERAL，最近一次领单用相关子查询；时长用 julianday 差。"""
    import datetime as _dt
    now = _dt.datetime.now(_dt.timezone.utc)
    last = "(SELECT max(n) FROM attempt x WHERE x.job_id = j.id)"
    jobs = conn.q(
        "SELECT j.*, a.worker AS a_worker, a.started_at AS a_start, a.heartbeat_at AS a_beat, a.finished_at AS a_end"
        f" FROM job j LEFT JOIN attempt a ON a.job_id = j.id AND a.n = {last}"
        # 12-06 Cloudflare 用量：原写法 OR 让 job 全表扫（每周 2.9 万次读 0.93B）；改成两路索引 UNION，
        # 近期已完成的走 job_finished（finished_at 倒序，凑够 LIMIT 就停）
        " WHERE j.id IN (SELECT id FROM job WHERE status IN ('running', 'queued')"
        "         UNION SELECT id FROM (SELECT id FROM job WHERE finished_at IS NOT NULL"
        "         ORDER BY finished_at DESC, id DESC LIMIT ?))"
        " ORDER BY CASE j.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,"
        "          CASE WHEN j.status = 'queued' THEN j.priority END, CASE WHEN j.status = 'queued' THEN j.created_at END,"
        "          j.finished_at DESC NULLS LAST, j.id DESC", [RECENT])
    for j in jobs:      # a_* 列名不在 d1.TIME_COLS 里
        for k in ("a_start", "a_beat", "a_end"):
            if isinstance(j.get(k), str):
                j[k] = _dt.datetime.fromisoformat(j[k].replace("Z", "+00:00"))
    done = conn.q(
        "SELECT j.kind, json_extract(j.spec, '$.steps') AS steps, json_extract(j.spec, '$.pages') AS pages,"
        " (julianday(a.finished_at) - julianday(a.started_at)) * 86400 AS secs FROM attempt a"
        " CROSS JOIN job j ON j.id = a.job_id"      # CROSS JOIN 固定从 attempt_succeeded 索引倒序取起
        " WHERE a.outcome = 'succeeded' AND j.status = 'succeeded' ORDER BY a.finished_at DESC LIMIT 200")
    for d in done:
        if isinstance(d.get("steps"), str):
            try:
                d["steps"] = json.loads(d["steps"])
            except ValueError:
                pass
        if d.get("pages") is not None and not isinstance(d["pages"], str):
            d["pages"] = json.dumps(d["pages"], ensure_ascii=False) if isinstance(d["pages"], (list, dict)) \
                else str(d["pages"])
    return jobs, done, now


def _read_pg(conn, S):
    now = conn.execute("SELECT now()").fetchone()[0]
    jobs = S._rows(conn.execute(
        "SELECT j.*, a.worker AS a_worker, a.started_at AS a_start, a.heartbeat_at AS a_beat, a.finished_at AS a_end"
        " FROM jobs.job j LEFT JOIN LATERAL (SELECT * FROM jobs.attempt a WHERE a.job_id = j.id"
        "  ORDER BY a.n DESC LIMIT 1) a ON true"
        " WHERE j.status IN ('running', 'queued')"
        "    OR (j.status IN ('succeeded', 'failed', 'blocked', 'cancelled') AND j.id IN"
        "        (SELECT id FROM jobs.job WHERE status IN ('succeeded', 'failed', 'blocked', 'cancelled')"
        "         ORDER BY finished_at DESC NULLS LAST, id DESC LIMIT %s))"
        " ORDER BY CASE j.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,"
        "          CASE WHEN j.status = 'queued' THEN j.priority END, CASE WHEN j.status = 'queued' THEN j.created_at END,"
        "          j.finished_at DESC NULLS LAST, j.id DESC", (RECENT,)))
    # 同类已成功任务的耗时（该任务成功那次领单的起止）
    # 只取 _kind 要的两项（整份 spec 每条约 0.7 KB，看板每次领单、心跳都重算，2026-11-02 中心库流量排查）
    done = S._rows(conn.execute(
        "SELECT j.kind, j.spec->'steps' AS steps, j.spec->>'pages' AS pages,"
        " extract(epoch FROM a.finished_at - a.started_at) AS secs FROM jobs.job j"
        " JOIN jobs.attempt a ON a.job_id = j.id AND a.outcome = 'succeeded'"
        " WHERE j.status = 'succeeded' ORDER BY a.finished_at DESC LIMIT 200"))
    return jobs, done, now



_TITLES_TTL_S = 3600          # 书名表一小时读一次
_TITLES_FAIL_S = 900          # 读失败退避 15 分钟，不每拍重试
_titles: dict = {"at": 0.0, "ok": False, "v": {}}


def _central_db():
    global _central
    if _central is None:
        from .._cv import jobs_store as S
        _central = S.DB(S.connect_central)
    return _central


def _fetch_titles(t: float) -> None:
    c = _titles
    try:
        from .._cv import jobs_store as S
        rows = _central_db()(lambda conn: S._rows(conn.execute(
            "SELECT book_id, min(book_title) AS t FROM progress.volume WHERE book_title IS NOT NULL GROUP BY book_id")))
        c.update(at=t, ok=True, v={r["book_id"]: r["t"] for r in rows})
    except BaseException as e:  # noqa: BLE001  读不到进度表（含没配中心库令牌的 SystemExit）就只用登记的简称
        if isinstance(e, KeyboardInterrupt):
            raise
        c.update(at=t, ok=False, v={})


def _book_titles(now: float | None = None, *, sync: bool = True) -> dict:
    """book_id → 书名。书名在中心库 progress.volume，**不在任务库**：以前拿任务库连接去读，任务库是 D1 guji-jobs 时每拍一次
    「no such table: progress_volume」500（12-23 Web：每 10 分钟 510 次；5xx 还会重试 5 次、每次白等约 30 秒，拖慢 run-one／work／submit）。
    现在走中心库连接，读到缓存 1 小时，失败缓存空表 15 分钟（退避），读不到就只用登记的简称。
    ``sync=False``（看板渲染用）：缓存过期只在后台线程刷新，本次立刻用旧的，不让 run-one／work／submit 等它。"""
    t = time.time() if now is None else now
    c = _titles
    if c["at"] and t - c["at"] < (_TITLES_TTL_S if c["ok"] else _TITLES_FAIL_S):
        return c["v"]
    if sync:
        _fetch_titles(t)
        return c["v"]
    if not c.get("busy"):
        c["busy"] = True

        def go():
            try:
                _fetch_titles(time.time())
            finally:
                c["busy"] = False
        import threading
        threading.Thread(target=go, daemon=True).start()
    return c["v"]

def _table(conn, S, jobs, done_rows, now) -> dict:
    done = [{"kind": d["kind"], "spec": {"steps": d["steps"], "pages": d["pages"]}, "secs": d["secs"]}
            for d in done_rows]
    hist: dict[tuple, list[float]] = {}
    for d in done:
        k = _kind(d)
        if len(hist.setdefault(k, [])) < 30 and d["secs"] and float(d["secs"]) > 30:
            hist[k].append(float(d["secs"]))
    results = {}
    for r in S._rows(conn.execute("SELECT job_id, name FROM jobs.result WHERE kind = 'pack' AND job_id = ANY(%s)"
                                  " ORDER BY id", ([j["id"] for j in jobs],))):   # 只取看板上这些任务的，不再整表读
        results.setdefault(r["job_id"], r["name"])
    titles = _book_titles(sync=False)
    ahead = 0
    rows = []
    for j in jobs:
        st = j["status"]
        row = {"id": j["id"], "bookid": _book_name(j.get("book_id"), titles), "book": j["book"] or "—", "kind": j["kind"], "status": _STATUS.get(st, st),
               "config": _config(j), "who": j["submitted_by"], "worker": "—", "stage": "—",
               "submitted": _la(j["created_at"]), "started": "—", "elapsed": "—", "eta": "—",
               "result": results.get(j["id"]) or "—", "note": (j["why"] or "")[:80]}
        if st == "running":
            row["worker"] = j["a_worker"] or "—"
            row["stage"] = (j["stage"] or "—") + (f"（{j['progress']}）" if j.get("progress") else "")
            row["started"] = _la(j["a_start"])
            el = (now - j["a_start"]).total_seconds() if j["a_start"] else None
            row["elapsed"] = _mins(el) if el is not None else "—"
            h = hist.get(_kind(j))
            if h and j["a_start"] is not None:
                med = statistics.median(h)
                from datetime import timedelta
                row["eta"] = _la(j["a_start"] + timedelta(seconds=med)) if el <= med else "已超预估"
        elif st == "queued":
            ahead += 1
            row["stage"] = f"前面还有 {ahead - 1} 条排队"
            if j.get("run_after") and j["run_after"] > now:
                row["stage"] += f"，冷却到 {_la(j['run_after'])}"
            h = hist.get(_kind(j))
            if h:
                row["eta"] = f"约 {_mins(statistics.median(h))}"
        else:
            row["worker"] = j["a_worker"] or "—"
            row["started"] = _la(j["a_start"])
            if j["a_start"] and j["a_end"]:
                row["elapsed"] = _mins((j["a_end"] - j["a_start"]).total_seconds())
            row["eta"] = _la(j["finished_at"])
            if st in ("failed", "blocked") and j.get("error"):
                row["note"] = j["error"].splitlines()[0][:120]
        rows.append(row)
    cols = [("id", "号"), ("bookid", "书"), ("book", "册"), ("status", "状态"), ("elapsed", "已跑"),
            ("eta", "预计完成／结束"), ("kind", "种类"), ("config", "配置"),
            ("stage", "阶段／排队"), ("worker", "执行方"), ("started", "开始（洛杉矶）"),
            ("result", "结果包"), ("who", "提交人"), ("submitted", "提交时间"),
            ("note", "原因／说明")]
    data_at = now.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%m-%d %H:%M:%S")    # build 的时刻：旧快照别看着像新的
    return {"columns": [{"key": k, "label": lb} for k, lb in cols], "rows": rows, "data_at": data_at,
            "note": "任务库（guji_jobs ls）的快照（数据时刻 %s，洛杉矶）：在跑、排队、最近结束的 %d 条。预计完成按同类已成功任务的耗时中位数估，没有同类记录就不估；"
                    "已结束的任务这一列显示结束时间。每次领单、收尾和执行方心跳时更新，网站再按同步节奏搬过来。" % (data_at, RECENT)}


BOARD_TRIES = 3                                   # 看板写入遇 D1 overloaded 最多试几次
BOARD_BACKOFF_S = float(os.environ.get("GUJI_BOARD_BACKOFF_S") or 4)
_retry_at = 0.0                                   # 写失败后的退避：到这个时刻前任何发布（含 force）都不重写，手动 min_age=0 除外
_dirty = False                                   # 有 force 发布因快照太新被跳过，状态变化还没补写
_fails = 0                                        # 本进程看板写失败累计（写进 worker note，guji job workers 能看到，统计过载次数用）


def _overloaded(e: Exception) -> bool:
    t = str(e).lower()
    return any(k in t for k in ("overloaded", "too many resources", "cpu time limit", " 500 ", " 502 ", " 503 ", " 504 ", "429", "internal"))



def _dict_rows(cur) -> list[dict]:
    """中心库（d1conn）游标的 description 是 `(名,)` 元组，jobs_store._rows 要 `.name`：用它读中心库会 AttributeError。
    12-23 加的「发布前点查快照时间」因此一直被 except 吞掉、永远返回 None——每台执行方每 5 分钟都重写一次看板，
    D1 报 CPU time limit 时更是失败就立刻重试（12-28 cc-C-15）。这里两种 description 都认。"""
    names = [getattr(d, "name", None) or d[0] for d in (cur.description or [])]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _snapshot_age(now=None) -> float | None:
    """中心库里看板快照现有多旧（秒）：主键点查一行 `at`，很轻。读不到（没这行、连不上、时间认不出）→ None，调用方照旧发布。"""
    try:
        from .._cv import jobs_store as S
        rows = _central_db()(lambda conn: _dict_rows(conn.execute(
            "SELECT at FROM progress.metric WHERE book_id = '' AND vol = '' AND section = %s AND key = %s", (SECTION, KEY))))
        if not rows:
            return None
        from datetime import datetime, timezone
        at = datetime.fromisoformat(str(rows[0]["at"]).replace("Z", "+00:00"))
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        return max(0.0, (now or datetime.now(timezone.utc)).timestamp() - at.timestamp())
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        return None


def publish(db, *, force: bool = False, dry: bool = False, min_gap: float | None = None, min_age: float | None = None) -> dict | None:
    """整理并写进 progress.metric。`db` 是 `store.DB`；失败只返回 None，不影响跑单。
    `min_gap` 覆盖节流秒数（空闲执行方用长一点，省中心库流量）。
    `min_age`：快照比这还新就不重发（缺省：非 force 取节流秒数，force 取 FORCE_MIN_AGE_S；0＝一定发，手动 `guji job board` 用）。
    force 只免本进程的节流，不再免「别的执行方刚发过」：领单／收尾／心跳每台各 force 一次，几十台一起就是每几秒一次大写（12-28 实测快照才 13 秒前写的）。"""
    global _last, _dirty, _retry_at
    if not dry and min_age != 0 and time.time() < _retry_at:
        return None             # 刚写失败，还在退避期：force 也等（领单／收尾／心跳每台各 force 一次，不然超限时一齐重打）
    if not force and time.time() - _last < (_MIN_GAP_S if min_gap is None else min_gap):
        return None
    _last = time.time()
    if not dry:
        floor = min_age if min_age is not None else (FORCE_MIN_AGE_S if force else (_MIN_GAP_S if min_gap is None else min_gap))
        if _dirty and min_age is None:
            floor = min(floor, FORCE_MIN_AGE_S)      # 有一次 force 被跳过没写：补写只要快照过了 30 秒就放行，不等 5 分钟
        age = _snapshot_age() if floor > 0 else None
        if age is not None and age < floor:
            _dirty = _dirty or force
            # 快照够新就不重发，但本拍的状态变化（领单、收尾）不能丢：把节流记成「快照到下限那一刻就放行」，
            # 下一次非 force 发布（心跳／空闲轮询）一过那个时刻就补写一次，看板不会一直停在旧状态
            _last = time.time() - (_MIN_GAP_S if min_gap is None else min_gap) + max(1.0, floor - age)
            return None             # 别的执行方刚发过：谁先到谁发，这次不重复发布（也省一次大查询）；读不到时间就照旧发
    _dirty = False
    try:
        table = db(build)
        running = sum(1 for r in table["rows"] if r["status"] == "在跑")
        queued = sum(1 for r in table["rows"] if r["status"] == "排队")
        if dry:
            return table
        # 看板写进中心库 progress（D1），与任务库（jobs，美国机 Postgres 或 D1 guji-jobs）分开连
        global _central
        if _central is None:
            from .._cv import jobs_store as S
            _central = S.DB(S.connect_central)
        for i in range(BOARD_TRIES):
            try:
                _central(_put, table, f"在跑 {running}、排队 {queued}（数据时刻 {table.get('data_at', '?')}，洛杉矶）")
                break
            except Exception as e:      # noqa: BLE001
                # D1 一时 overloaded（12-22 #30286：整批已回滚）：退避重试几次再放弃；看板是快照，下一拍还会重写
                if i + 1 >= BOARD_TRIES or not _overloaded(e) or "cpu time limit" in str(e).lower():
                    raise       # CPU 超限：同一个写再重试只会再超一次，放弃这拍、走下面的退避
                time.sleep(BOARD_BACKOFF_S * (i + 1))
        global _fails
        _fails = 0              # 写成功：失败计数清零，退避恢复到最短
        return table
    except Exception as e:      # noqa: BLE001 —— 看板写不上不能拖垮执行方；进展以任务库为准，但原因要留下来
        _fails += 1
        # 没写成不再「下一拍马上重试」（D1 CPU 超限时每台执行方每拍都重打一次只会更糟）：按连续失败次数退避，每次多等 1 分钟，
        # 最多等满一个节流间隔；force 发布同样要等到点（_retry_at），写成功后 _fails 清零
        _retry_at = time.time() + min(60.0 * _fails, _MIN_GAP_S)
        _last = 0.0
        _report(db, f"看板写不上（本进程累计 {_fails} 次）：{type(e).__name__}: {str(e)[:150]}")
        return None


def _report(db, msg: str) -> None:
    """把失败原因写进本执行方的 note（guji job workers 能看到）并打到日志；再失败就算了。"""
    import sys
    from .._cv import jobs_store as S
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")      # 日志行带 UTC 时间，才能和守护停的时刻对上（12-28 cc-C-15）
    msg = f"{stamp} {msg}"
    print(f"[board] {msg}", file=sys.stderr, flush=True)
    try:
        db(lambda c: c.execute("UPDATE jobs.worker SET note=%s WHERE name=%s", (msg, S.who())))
    except Exception:       # noqa: BLE001
        pass


def _put(conn, table: dict, text: str) -> None:
    from ..datastore.d1conn import ProgrammingError
    try:
        with conn.transaction(guard=False):
            conn.execute("INSERT INTO progress.section (section, title, owner, description, sort) VALUES"
                         " (%s, '重跑任务', 'A30', '重跑、A/B、评测任务：配置、状态、已跑多久、预计完成（任务库 guji_jobs 的快照）', 40)"
                         " ON CONFLICT (section) DO NOTHING", (SECTION,))
            conn.execute("SELECT progress.put_metric('', '', %s, %s, %s, NULL, NULL, %s, %s, %s::jsonb, 10)",
                         (SECTION, KEY, "重跑任务", WRITER, text, json.dumps({"table": table}, ensure_ascii=False)))
    except ProgrammingError as e:
        if "no such table" in str(e):
            raise RuntimeError("中心库还没有 progress 表（schema_d1.sql）") from None
        raise
