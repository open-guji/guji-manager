"""任务库 D1 写法（store_d1）：在本机 SQLite 上跑与 D1 同一份 schema_d1.sql，走 store 的分派。"""
from __future__ import annotations

import pytest

from guji_manager.jobs import board, d1, store as S, store_d1


@pytest.fixture()
def conn():
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    yield c
    c.close()


def _spec(book="vol01", kind="rerun", **kw):
    return {"kind": kind, "book": book, "steps": {"from": "seg", "to": "seg"}, "cv_ref": "abcdef12", "pages": "all", **kw}


def _sub(conn, h, book="vol01", by="A20", **kw):
    return S.submit(conn, _spec(book), h, by=by, why="测", **kw)


def _set(conn, sql, *p):
    conn.batch([(sql, list(p))])


def test_submit_and_duplicate(conn):
    a = _sub(conn, "h1")
    assert a["status"] == "queued" and a["dup_status"] is None
    b = _sub(conn, "h1")
    assert b["status"] == "duplicate" and b["duplicate_of"] == a["id"] and b["dup_status"] == "queued"
    assert b["finished_at"] is not None
    c = _sub(conn, "h1", again=True)
    assert c["status"] == "queued"
    ev = S.detail(conn, b["id"])["events"]
    assert "不另跑" in ev[0]["msg"]
    assert [j["id"] for j in S.list_jobs(conn, status=["queued"])] == [a["id"], c["id"]]


def test_claim_one_per_book_and_seen(conn):
    a = _sub(conn, "h1")
    _sub(conn, "h2")                                   # 同册
    c = _sub(conn, "h3", book="vol02")
    got = S.claim(conn, "w1", session="s1", seen={"session": "s1", "done": 0})
    assert got is not None
    j, att = got
    assert j["id"] == a["id"] and j["status"] == "running" and j["attempts"] == 1
    assert att["n"] == 1 and att["worker"] == "w1" and att["lease_until"] > att["started_at"]
    w = S.workers(conn)[0]
    assert w["state"] == "busy" and w["job_id"] == a["id"] and w["online"] is True
    j2, _ = S.claim(conn, "w2")                        # vol01 在跑，跳到 vol02
    assert j2["id"] == c["id"]
    assert S.claim(conn, "w3", seen={"session": None, "done": 3}) is None
    w3 = [w for w in S.workers(conn) if w["name"] == "w3"][0]
    assert w3["state"] == "idle" and w3["job_id"] is None and w3["done"] == 3
    assert S.queue_depth(conn) == 1


def test_heartbeat_cancel_finish_notify(conn):
    a = _sub(conn, "h1")
    j, att = S.claim(conn, "w1")
    assert S.heartbeat(conn, att["id"], stage="seg", progress="3/10",
                       seen={"name": "w1", "state": "busy", "job_id": j["id"]}) == ""
    assert S.get(conn, a["id"])["progress"] == "3/10"
    assert S.cancel(conn, a["id"], "A20").startswith("已要求停下")
    assert S.heartbeat(conn, att["id"]) == "cancel"
    S.finish(conn, a["id"], att["id"], "succeeded")
    g = S.get(conn, a["id"])
    assert g["status"] == "succeeded" and g["finished_at"] is not None
    assert S.detail(conn, a["id"])["events"][-1]["msg"] == "完成"
    due = S.notify_due(conn)
    assert [g["by"] for g in due] == ["A20"] and [j["id"] for j in due[0]["jobs"]] == [a["id"]]
    assert due[0]["jobs"][0]["why"] is None and due[0]["jobs"][0]["warns"] == []
    assert S.notify_due(conn) == []
    S.notify_undo(conn, [a["id"]])
    assert len(S.notify_due(conn)) == 1


def test_notify_due_carries_warn_events(conn):
    a = _sub(conn, "h1")
    _j, att = S.claim(conn, "w1")
    S.event(conn, a["id"], att["id"], "uid", "补入账失败（不挡本单）", level="warn")
    S.finish(conn, a["id"], att["id"], "succeeded")
    job = S.notify_due(conn)[0]["jobs"][0]
    assert job["warns"] == ["uid：补入账失败（不挡本单）"]


def test_notify_waits_until_all_done(conn):
    a = _sub(conn, "h1")
    _sub(conn, "h2", book="vol02")
    j, att = S.claim(conn, "w1")
    S.finish(conn, j["id"], att["id"], "failed", error="代码错")
    assert S.get(conn, a["id"])["status"] == "failed"
    assert S.notify_due(conn) == []                    # 还有一条在排队，失败也还没满 FAIL_NOTIFY_MIN


def test_failed_notified_without_waiting_for_batch(conn, monkeypatch):
    monkeypatch.setattr(store_d1, "FAIL_NOTIFY_MIN", 0)
    a = _sub(conn, "h1")
    b = _sub(conn, "h2", book="vol02")
    c = _sub(conn, "h3", book="vol03")
    j, att = S.claim(conn, "w1")
    S.finish(conn, j["id"], att["id"], "succeeded")
    j2, att2 = S.claim(conn, "w1")
    S.finish(conn, j2["id"], att2["id"], "failed", error="代码错")
    due = S.notify_due(conn)                           # 第三条还在排队：只认领失败那条，成功的等整批
    assert [[x["id"] for x in g["jobs"]] for g in due] == [[j2["id"]]]
    assert due[0]["jobs"][0]["status"] == "failed"
    assert S.notify_due(conn) == []
    j3, att3 = S.claim(conn, "w1")
    S.finish(conn, j3["id"], att3["id"], "succeeded")
    due = S.notify_due(conn)                           # 整批跑完：补发剩下的成功单
    assert sorted(x["id"] for x in due[0]["jobs"]) == sorted({a["id"], b["id"], c["id"]} - {j2["id"]})


def test_env_failure_requeues_with_backoff(conn):
    a = _sub(conn, "h1")
    j, att = S.claim(conn, "w1")
    S.finish(conn, j["id"], att["id"], "failed", error="环境：连不上")
    g = S.get(conn, a["id"])
    assert g["status"] == "queued" and g["finished_at"] is None and g["run_after"] > g["updated_at"]
    assert S.claim(conn, "w1") is None                 # 退避中
    assert S.claim(conn, "w1", only=a["id"]) is not None   # 指名领不受退避


def test_same_env_error_twice_stops_requeue(conn):
    """12-22 #30776：同一张单在两台机器报一字不差的环境错，不再自动退回再派，落 failed 通知提交方；不同的错仍退回。"""
    a = _sub(conn, "h1")
    j, att = S.claim(conn, "w1")
    S.finish(conn, j["id"], att["id"], "failed", error="环境：run：本机决定 501 条")
    assert S.get(conn, a["id"])["status"] == "queued"
    j, att = S.claim(conn, "w2", only=a["id"])
    S.finish(conn, j["id"], att["id"], "failed", error="环境：别的错")
    assert S.get(conn, a["id"])["status"] == "queued"
    j, att = S.claim(conn, "w3", only=a["id"])
    S.finish(conn, j["id"], att["id"], "failed", error="环境：别的错")
    assert S.get(conn, a["id"])["status"] == "failed"


def test_stale_finish_after_reap_only_logs(conn):
    a = _sub(conn, "h1")
    j, att = S.claim(conn, "w1")
    _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
    assert S.reap(conn) == [(a["id"], "queued")]
    assert S.heartbeat(conn, att["id"]) == "lost"
    S.finish(conn, a["id"], att["id"], "cancelled")
    g = S.get(conn, a["id"])
    assert g["status"] == "queued"
    ev = S.detail(conn, a["id"])["events"]
    assert "已被收回（lost）" in ev[-1]["msg"] and "失联，租约过期" in ev[-2]["msg"]
    assert S.claim(conn, "w2") is None                  # 失联一次转只派单（优先级 1000）：自领领不到
    assert S.get(conn, a["id"])["priority"] == 1000
    j2, att2 = S.claim(conn, "w2", only=a["id"])
    assert att2["n"] == 2 and j2["attempts"] == 2


def test_reap_cancel_requested_becomes_cancelled(conn):
    """在跑的单被要求停下后执行会话失联（整机暂停）：租约过期记取消，不退回排队（11-26 全唐文撤单后又被领走）。"""
    a = _sub(conn, "h1")
    j, att = S.claim(conn, "w1")
    S.cancel(conn, a["id"], "QTW")
    _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
    assert S.reap(conn) == [(a["id"], "cancelled")]
    g = S.get(conn, a["id"])
    assert g["status"] == "cancelled" and g["finished_at"] is not None and "要求停下" in g["error"]
    assert "记取消" in S.detail(conn, a["id"])["events"][-1]["msg"]
    assert S.claim(conn, "w2") is None

def test_reap_exhausts_after_free_lost(conn):
    a = _sub(conn, "h1")
    for i in range(4):
        _, att = S.claim(conn, f"w{i}", only=a["id"])
        _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
        out = store_d1.reap(conn, free=1)
        if i < 3:
            assert out == [(a["id"], "queued")]
    assert out == [(a["id"], "failed")]
    assert "失联 4 次" in S.get(conn, a["id"])["error"]


def test_reap_stops_after_8_lost_even_if_free(conn):
    """12-22 数据回放：失联满 8 次不再无限重排，停下报人（免费失联额度再大也一样）。"""
    a = _sub(conn, "h8")
    out = None
    for i in range(8):
        _, att = S.claim(conn, f"w{i}", only=a["id"])
        _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
        out = store_d1.reap(conn, free=100)
        if i < 7:
            assert out == [(a["id"], "queued")]
    assert out == [(a["id"], "failed")]
    assert "失联 8 次" in S.get(conn, a["id"])["error"]


def test_blocked_by_failed_dependency(conn):
    a = _sub(conn, "h1")
    b = _sub(conn, "h2", book="vol02", depends_on=[a["id"]])
    assert S.claim(conn, "w1", kinds=["rerun"])[0]["id"] == a["id"]
    assert S.claim(conn, "w2") is None                 # 依赖没成
    j = S.get(conn, a["id"])
    att = S.detail(conn, a["id"])["attempts_rows"][0]
    S.finish(conn, j["id"], att["id"], "failed", error="坏")
    got = S.claim(conn, "w2", reap_too=True, seen={"done": 0})
    assert got is None
    g = S.get(conn, b["id"])
    assert g["status"] == "blocked" and "#%d（failed）" % a["id"] in g["error"]


def test_retry_bump_cancel_queued(conn):
    a = _sub(conn, "h1")
    assert S.bump(conn, a["id"], 5, "A20")
    assert S.get(conn, a["id"])["priority"] == 5
    assert S.cancel(conn, a["id"], "A20") == "已取消"
    assert S.cancel(conn, a["id"], "A20") == "已是 cancelled，不用取消"
    assert S.cancel(conn, 999, "A20") == "没有这条"
    assert not S.bump(conn, a["id"], 1, "A20")
    assert S.retry(conn, a["id"], "A20")
    assert S.get(conn, a["id"])["status"] == "queued"


def test_cancel_blocked(conn):
    """依赖没成功、标 blocked 的单也能撤，记事件和操作人（11-26 CV0 撤钉 60ec7603 的单只能直接改库）。"""
    a = _sub(conn, "h1")
    _set(conn, "UPDATE job SET status = 'blocked' WHERE id = ?", a["id"])
    assert S.cancel(conn, a["id"], "CV0") == "已取消"
    assert S.get(conn, a["id"])["status"] == "cancelled"
    ev = [e for e in S.detail(conn, a["id"])["events"] if e["stage"] == "cancel"]
    assert ev and ev[-1]["msg"].startswith("CV0 取消")


def test_results_events_and_board(conn):
    a = _sub(conn, "h1")
    j, att = S.claim(conn, "w1")
    S.event(conn, j["id"], att["id"], "seg", "跑完", secs=1.5, data={"n": 1})
    S.add_result(conn, j["id"], att["id"], "pack", "vol01@r1", data={"pages": 3})
    S.finish(conn, j["id"], att["id"], "succeeded")
    r = S.results(conn, j["id"], "pack")
    assert r[0]["name"] == "vol01@r1" and r[0]["data"] == {"pages": 3}
    _sub(conn, "h2", book="vol02")
    t = board.build(conn)
    ids = [x["id"] for x in t["rows"]]
    assert ids == [ids[0], a["id"]] and t["rows"][1]["result"] == "vol01@r1"


def test_psycopg_style_execute(conn):
    a = _sub(conn, "h1")
    from guji_manager.jobs import stats
    S.claim(conn, "w1")
    att = stats.fetch_attempts(conn, [a["id"]])
    assert att[a["id"]][0]["worker"] == "w1"
    with conn.transaction():
        conn.execute("UPDATE jobs.worker SET note=%s WHERE name=%s", ("hi", "w1"))
    assert conn.execute("SELECT count(*) FROM jobs.job WHERE id = ANY(%s)", ([a["id"]],)).fetchone()[0] == 1


def test_iso_z_matches_now_format(conn):
    import datetime as dt
    now = conn.q(f"SELECT {d1.NOW} AS x")[0]["x"]
    assert isinstance(now, str) and now.endswith("Z") and len(now) == 24
    assert d1.iso_z(dt.datetime(2026, 1, 2, 3, 4, 5, 678000, tzinfo=dt.timezone.utc)) == "2026-01-02T03:04:05.678Z"


def test_perf_push_and_top_on_d1(conn, monkeypatch):
    import datetime as dt
    from guji_manager.jobs import perf_push
    t = dt.datetime.now(dt.timezone.utc)
    head = {"run_id": "r1", "grp": None, "book": "vol01", "book_id": None, "pipeline": "p", "steps": ["seg"],
            "n_pages": 3, "jobs": 2, "force": False, "job_id": 7, "cv_version": "0.9.0", "cv_commit": "x",
            "host": "h", "machine": "{}", "argv": "[]", "started_at": t, "finished_at": t, "wall_s": 9.0,
            "stopped": False}
    step = {"run_id": "r1", "step": "seg", "pages": 3, "ok": 3, "skipped": 0, "failed": 0, "jobs": 2, "wall_s": 9.0,
            "compute_s": 8.0, "p50_s": 2.0, "p90_s": 3.0, "max_s": 3.5, "parallel_eff": 0.9, "cpu_s": 1.0,
            "child_cpu_s": 0.0, "peak_rss_mb": 100, "overhead": None, "spans": None, "counts": None, "slowest": "[]"}
    perf_push._push_d1(conn, head, [step])
    perf_push._push_d1(conn, head, [step])            # 重推幂等
    assert conn.q("SELECT count(*) AS n FROM perf_step")[0]["n"] == 1
    assert conn.q("SELECT started_at FROM perf_run")[0]["started_at"].tzinfo is not None

    class Keep:                                       # remote_top 用完会 close，别关掉测试的库
        is_d1 = True
        q = staticmethod(conn.q)

        def close(self):
            pass
    monkeypatch.setattr(S, "connect", lambda: Keep())
    top = perf_push.remote_top(days=1)
    assert top[0]["step"] == "seg" and top[0]["pages_run"] == 3 and top[0]["p50_s"] == 2.0
    assert perf_push.remote_top(days=1, book="vol02") == []


def test_manager_min_new_worker_skips_old_worker_trigger_rolls_back(conn, monkeypatch):
    """单子要 manager≥X：新版执行方领单 SQL 先按自己版本过滤（跳过、去领别的）；
    旧版执行方的领单 SQL 不认这个字段，由 schema 里的触发器整批回滚，单子留在排队（#18365）。"""
    import guji_manager
    from guji_manager.jobs import spec as SP
    hi = S.submit(conn, _spec("vol01", manager_min="9.0.0", manager_min_n=SP.version_n("9.0.0")), "h1", by="A", why="测")
    lo = _sub(conn, "h2", book="vol02")
    j, _ = S.claim(conn, "w-new", seen={"session": None, "done": 0})   # 本包版本 < 9.0.0：跳过 hi
    assert j["id"] == lo["id"]
    assert S.claim(conn, "w-new") is None
    # 旧执行方：领单 SQL 不过滤（版本当成很大），但 worker 表登记的是旧版本 → 触发器挡
    _set(conn, "INSERT INTO worker (name, runner) VALUES (?, ?)", "w-old", "9e97761c m0.7.12")
    monkeypatch.setattr(guji_manager, "__version__", "99.0.0")
    with pytest.raises(Exception, match="manager_min"):
        S.claim(conn, "w-old")
    row = S.detail(conn, hi["id"])
    assert row["status"] == "queued" and row["attempts"] == 0 and not row["attempts_rows"]
    # 登记版本够了才领得到
    _set(conn, "UPDATE worker SET runner = ? WHERE name = ?", "b7a637c7 m9.0.1", "w-old")
    j, att = S.claim(conn, "w-old")
    assert j["id"] == hi["id"] and att["worker"] == "w-old"


def test_version_n():
    from guji_manager.jobs import spec as SP
    assert SP.version_n("0.7.14") == 7014 and SP.version_n("1.2.3.dev4") == 1_002_003
    with pytest.raises(SP.SpecError):
        SP.version_n("0.7")


def test_init_split_keeps_manager_min_trigger():
    """正式库靠 store_d1.init 建表：它按「;换行」切、丢掉以 -- 开头的段。触发器要整条留下、能编译。"""
    import sqlite3
    from importlib import resources
    text = resources.files(store_d1.__package__).joinpath("schema_d1.sql").read_text(encoding="utf-8")
    stmts = [s.strip() for s in text.split(";\n") if s.strip() and not s.strip().startswith("--")]
    trig = [s for s in stmts if "attempt_manager_min" in s]
    assert len(trig) == 1 and trig[0].rstrip().endswith("END")
    c = sqlite3.connect(":memory:")
    c.executescript(text)
    c.execute("DROP TRIGGER attempt_manager_min")
    c.execute(trig[0])


def test_claim_skip_books(conn):
    """读不了缺省书私仓的执行方只跳过那部书的单（含没写 book_id 的缺省书单），别的书照领（12-06 w2-2/4/15）。"""
    a = _sub(conn, "hz1")                                              # 缺省书（book_id 空）
    c = _sub(conn, "hq1", book="vol02")
    _set(conn, "UPDATE job SET book_id = '995ejelvk0' WHERE id = ?", c["id"])
    got = S.claim(conn, "w1", skip_books=["96mid1ogzk"])
    assert got is not None and got[0]["id"] == c["id"]
    assert S.claim(conn, "w1", skip_books=["96mid1ogzk"]) is None      # 只剩缺省书的单
    assert S.claim(conn, "w2")[0]["id"] == a["id"]                     # 读得了的机器照领


def test_reclaim_own_on_restart(conn):
    """执行方重起（同名同会话）：上个进程没收尾的领单当场收回排队，不等 10 分钟租约（12-08 全唐文失联）。"""
    a = _sub(conn, "h1")
    b = _sub(conn, "h2", book="vol02")
    _, att = S.claim(conn, "w1", session="s1")
    _, other = S.claim(conn, "w2", session="s2")
    assert S.reclaim_own(conn, "w1", session="sX") == []          # 会话不同不动
    assert S.reclaim_own(conn, "w1", session="s1") == [(a["id"], "queued")]
    assert S.heartbeat(conn, att["id"]) == "lost"
    assert S.get(conn, b["id"])["status"] == "running"            # 别人的不动
    assert S.heartbeat(conn, other["id"]) != "lost"
    assert S.reclaim_own(conn, "w1", session="s1") == []


def test_claim_heavy_anyone_any_pool(conn, monkeypatch):
    """12-16 Sheldon 定：不分轻重单，含 row_segment／glyph_match 的 rerun/ab，bench／roundcheck 任何机器都能领。"""
    monkeypatch.delenv("GUJI_JOBS_HEAVY_POOL", raising=False)
    monkeypatch.setenv("GUJI_JOBS_HEAVY_POOL", "w2-")
    with pytest.raises(SystemExit, match="GUJI_JOBS_HEAVY_POOL"):        # 旧变量已删，设着就报错
        S.claim(conn, "worker-7")
    monkeypatch.delenv("GUJI_JOBS_HEAVY_POOL")
    ids = {}
    for i, st in enumerate([{"from": None, "to": None}, {"from": "border_detect", "to": "row_segment"},
                            {"from": "glyph_match", "to": None}]):
        ids[i] = S.submit(conn, _spec(f"h{i}", steps=st), f"h{i}", by="A20", why="测")["id"]
    got = [S.claim(conn, "worker-7")[0]["id"], S.claim(conn, "worker-8")[0]["id"], S.claim(conn, "cc-B-1")[0]["id"]]
    assert sorted(got) == sorted(ids.values())


def _subb(conn, h, batch, book="vol01", by="A20"):
    return S.submit(conn, _spec(book, batch=batch), h, by=by, why="测")


def _run(conn, outcome, error=None):
    j, att = S.claim(conn, "w1")
    S.finish(conn, j["id"], att["id"], outcome, error=error)
    return j


def test_batch_notified_when_batch_done_even_if_other_jobs_queued(conn):
    a = _subb(conn, "b1", "批A", book="vol01")
    b = _subb(conn, "b2", "批A", book="vol02")
    _subb(conn, "b3", "批B", book="vol03")          # 另一批还在排队，不挡批A
    _sub(conn, "n1", book="vol04")                   # 无批次单也在排队
    _run(conn, "succeeded")
    assert S.notify_due(conn) == []                  # 批A 还有一条没跑
    _run(conn, "succeeded")
    due = S.notify_due(conn)
    assert len(due) == 1 and due[0]["batch"] == "批A" and due[0]["done"] is True
    assert sorted(j["id"] for j in due[0]["jobs"]) == sorted([a["id"], b["id"]])
    assert due[0]["counts"] == {"succeeded": 2} and due[0]["total"] == 2
    from guji_manager.jobs import notify as N
    assert "批次「批A」全部结束：共 2 条，2 成功" in N.message(due[0]["jobs"], due[0])


def test_batch_failure_first_then_summary(conn, monkeypatch):
    monkeypatch.setattr(store_d1, "FAIL_NOTIFY_MIN", 0)
    _subb(conn, "b1", "批A", book="vol01")
    _subb(conn, "b2", "批A", book="vol02")
    bad = _run(conn, "failed", error="代码错")
    due = S.notify_due(conn)                         # 失败立刻单独通知，批次未完
    assert [j["id"] for j in due[0]["jobs"]] == [bad["id"]] and due[0]["done"] is False
    from guji_manager.jobs import notify as N
    assert "批次「批A」有 1 条未成" in N.message(due[0]["jobs"], due[0])
    _run(conn, "succeeded")
    due = S.notify_due(conn)                         # 整批结束：汇总，已通知的失败不重列
    assert due[0]["done"] is True and due[0]["counts"] == {"failed": 1, "succeeded": 1}
    msg = N.message(due[0]["jobs"], due[0])
    assert "共 2 条，1 成功，1 未成" in msg and "已另行通知" in msg


def test_batch_not_in_hash():
    from guji_manager.jobs import spec as SP
    a = SP.normalize(_spec(), resolve=lambda r: "a" * 40)
    b = SP.normalize(_spec(batch="批A"), resolve=lambda r: "a" * 40)
    assert b["batch"] == "批A" and "batch" not in a
    assert SP.spec_hash(a) == SP.spec_hash(b)


def test_failure_waits_five_minutes_when_batch_still_open(conn, monkeypatch):
    """失败先于其他单结束：收尾不满 FAIL_NOTIFY_MIN（缺省 5）分钟不通知，满了才单独通知（批次未完）。"""
    monkeypatch.setattr(store_d1, "FAIL_NOTIFY_MIN", 5.0)
    _subb(conn, "f1", "批F", book="vol01")
    _subb(conn, "f2", "批F", book="vol02")
    bad = _run(conn, "failed", error="退出码 2")
    assert S.notify_due(conn) == []                  # 刚失败、批次还有一条排队：不发
    _set(conn, "UPDATE job SET finished_at = strftime('%Y-%m-%dT%H:%M:%fZ','now','-6 minutes') WHERE id = ?", bad["id"])
    due = S.notify_due(conn)                         # 过了 5 分钟：单独通知，批次未完
    assert [j["id"] for j in due[0]["jobs"]] == [bad["id"]] and due[0]["done"] is False
    assert S.notify_due(conn) == []                  # 不重发


def _lose(conn, worker, n, hours_ago=0.1):
    """让 worker 连续领 n 单并失联（租约过期、被收回），失联时刻设成 hours_ago 小时前。"""
    for i in range(n):
        _sub(conn, f"lost-{worker}-{i}-{hours_ago}", book=f"lb-{worker}-{i}")
        got = S.claim(conn, worker)
        assert got is not None, i
        _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", got[1]["id"])
        store_d1.reap(conn)
    _set(conn, "UPDATE attempt SET finished_at = strftime('%Y-%m-%dT%H:%M:%fZ','now',?) WHERE worker = ? AND outcome = 'lost'",
         f"-{int(hours_ago * 3600)} seconds", worker)


def test_no_backoff_after_lost_streak(conn):
    """12-16 Sheldon 定：取消连续失联退避。连续失联 3 次照样领单；重型单也领。"""
    _lose(conn, "cc-X-1", 3, hours_ago=0.1)
    _sub(conn, "later", book="lb-new")
    assert S.claim(conn, "cc-X-1") is not None


def test_succeeded_notified_without_waiting_for_queue(conn, monkeypatch):
    """12-11：名下还有单在排队，成功单收尾满 DONE_NOTIFY_MIN 就单独通知，不再等整批／名下清空。"""
    monkeypatch.setattr(store_d1, "DONE_NOTIFY_MIN", 0)
    a = _sub(conn, "h1")
    _sub(conn, "h2", book="vol02")                     # 这条一直排队
    j, att = S.claim(conn, "w1")
    S.finish(conn, j["id"], att["id"], "succeeded")
    due = S.notify_due(conn)
    assert [[x["id"] for x in g["jobs"]] for g in due] == [[j["id"]]]
    assert S.notify_due(conn) == []


def test_manager_pin_only_exact_version_claims(conn, monkeypatch):
    """manager_pin：版本高于或低于钉的执行方都不领，恰好那一版才领。"""
    import guji_manager
    from guji_manager.jobs import spec as SP
    pin = S.submit(conn, _spec("vol01", manager_pin="9.0.0", manager_min="9.0.0",
                               manager_min_n=SP.version_n("9.0.0"), manager_max_n=SP.version_n("9.0.0")), "p1", by="A", why="测")
    monkeypatch.setattr(guji_manager, "__version__", "9.0.1")
    assert S.claim(conn, "w-hi", seen={"session": None, "done": 0}) is None      # 更新的不领
    monkeypatch.setattr(guji_manager, "__version__", "9.0.0")
    _set(conn, "INSERT INTO worker (name, runner) VALUES (?, ?)", "w-eq", "b7a637c7 m9.0.0")
    j, _ = S.claim(conn, "w-eq")
    assert j["id"] == pin["id"]


def test_drained_machine_self_claim_blocked_but_dispatch_ok(conn):
    """排空（enabled=0）的机器不自领，但指定单号（派单 run-one）照领。"""
    a = _sub(conn, "h1")
    _set(conn, "INSERT INTO machine (id, name, machine_uuid, env_kind, enabled, pool) VALUES ('wd', 'wd', 'u', 'wsl', 0, 'heavy')")
    assert S.claim(conn, "wd") is None
    got = S.claim(conn, "wd", only=a["id"])
    assert got is not None and got[0]["id"] == a["id"]


def test_priority_1000_is_dispatch_only(conn):
    """优先级 ≥1000 的单自领领不到，指定单号（派单 run-one）才领得到。"""
    a = S.submit(conn, _spec("vol01"), "hx", by="A20", why="测", priority=1000)
    assert S.claim(conn, "w1") is None
    got = S.claim(conn, "w1", only=a["id"])
    assert got is not None and got[0]["id"] == a["id"]


def test_why_unclaimable_same_book_and_status(conn):
    """run-one 领不到时能说出具体条件：同册互斥（哪张在跑）、状态不是 queued。"""
    a = _sub(conn, "h1")
    b = S.submit(conn, _spec("vol01", kind="roundcheck"), "h2", by="A20", why="测")
    S.claim(conn, "w1", only=a["id"])
    why = S.why_unclaimable(conn, b["id"])
    assert any("同册互斥" in x and f"#{a['id']}" in x for x in why), why
    why2 = S.why_unclaimable(conn, a["id"])
    assert any("不是 queued" in x for x in why2), why2
    assert S.why_unclaimable(conn, 99999) == ["#99999 不存在"]


def test_list_jobs_order_and_limit_without_full_sort(conn):
    """12-22 list_jobs 改成按段取号再取整行：在跑在前、排队按优先级再号、其余号倒序；limit、过滤照旧。"""
    ids = []
    for i in range(6):
        ids.append(_sub(conn, f"h{i}", book=f"v{i}", priority=100 if i % 2 else 50)["id"])
    _set(conn, "UPDATE job SET status='succeeded' WHERE id = ?", ids[0])
    _set(conn, "UPDATE job SET status='running' WHERE id = ?", ids[1])
    got = [j["id"] for j in S.list_jobs(conn, limit=10)]
    assert got == [ids[1], ids[2], ids[4], ids[3], ids[5], ids[0]]   # 在跑；排队（优先级 50 先，再 100，各按号）；其余
    assert len(S.list_jobs(conn, limit=2)) == 2
    assert [j["id"] for j in S.list_jobs(conn, status=["succeeded"])] == [ids[0]]
    assert [j["id"] for j in S.list_jobs(conn, book="v3")] == [ids[3]]


def test_slow_log_records_head_without_params(tmp_path, monkeypatch):
    """12-22 慢语句本地记录：超阈值只记语句头（空白合并）、条数、耗时、Worker 回报的 meta，不记参数。"""
    import json as _json
    log = tmp_path / "slow.log"
    monkeypatch.setenv("GUJI_JOBS_SLOW_LOG", str(log))
    monkeypatch.setattr(d1, "SLOW_S", 3.0)
    monkeypatch.setattr(d1, "SLOW_ROWS", 20000)
    d1._slow_log("read", ["SELECT  *\n FROM job WHERE token = 'secret'"], 0.2, None)        # 不够慢、没 meta：不记
    assert not log.exists()
    d1._slow_log("read", ["SELECT  a\n FROM job"], 0.2, {"rows_read": 50000, "duration": 1.5})
    d1._slow_log("batch-fail", ["UPDATE job SET x = 1", "INSERT INTO event VALUES (1)"], 9.0, None)
    rows = [_json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["stmts"] == ["SELECT a FROM job"] and rows[0]["rows_read"] == 50000
    assert rows[1]["kind"] == "batch-fail" and rows[1]["n"] == 2 and rows[1]["secs"] == 9.0


def test_reap_defers_when_many_leases_expire_at_once(conn):
    """同一次有 ≥5 条领单刚过期：多半是任务库卡了，缓 3 分钟再收（心跳续上就不判失联）；过期很久的照收；少量过期立即收。"""
    ids = []
    for i in range(6):
        a = _sub(conn, f"hm{i}", book=f"vol1{i}")
        _, att = S.claim(conn, f"w{i}")
        ids.append((a["id"], att["id"]))
    for _, aid in ids:      # 刚过期 10 秒
        _set(conn, "UPDATE attempt SET lease_until = strftime('%Y-%m-%dT%H:%M:%fZ','now','-10 seconds') WHERE id = ?", aid)
    assert S.reap(conn) == []                                # 6 条同时过期、都没过 3 分钟：缓一轮
    _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", ids[0][1])
    out = S.reap(conn)                                       # 过期很久的那条照收
    assert out == [(ids[0][0], "queued")]


def test_lost_job_becomes_dispatch_only(conn, monkeypatch):
    """12-22：cc-C 自领 8 分钟以上的长单必丢（一小时约 47 次，cc-B 派单 0 次）：失联一次的单转优先级 1000（只派单）；
    取消中的单不改；已是 1000 的不动；GUJI_JOBS_LOST_TO_DISPATCH=0 关。"""
    a = _sub(conn, "h1", book="vol01")
    b = _sub(conn, "h2", book="vol02")
    for _ in (a, b):
        j, att = S.claim(conn, "w1")
        _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
        S.reap(conn)
    assert S.get(conn, a["id"])["priority"] == 1000 and S.get(conn, b["id"])["priority"] == 1000
    monkeypatch.setattr(store_d1, "LOST_TO_DISPATCH", False)
    c = _sub(conn, "h3", book="vol03")
    j, att = S.claim(conn, "w2", only=c["id"])
    _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
    S.reap(conn)
    assert S.get(conn, c["id"])["priority"] == 100


def test_reap_writes_lost_reason(conn):
    """CV0 12-22：失联原因由收回租约的一方写进 attempt.log_tail（JSON，不加列）：阶段、静默秒数、机器、派单还是自领。"""
    import json as _j
    a = _sub(conn, "h1", book="vol01")
    j, att = S.claim(conn, "cc-C-3")
    S.progress(conn, a["id"], att["id"], "run", "[3/9] 30% row_segment p12: 完成 3.2s") if hasattr(S, "progress") else None
    _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z', heartbeat_at = '2000-01-01T00:04:00.000Z',"
               " started_at = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
    S.reap(conn)
    row = S.detail(conn, a["id"])["attempts_rows"][0]
    lost = _j.loads(row["log_tail"])["lost"]
    assert row["outcome"] == "lost" and lost["code"] == "LEASE_LOST" and lost["worker"] == "cc-C-3"
    assert lost["mode"] == "self" and lost["ran_s"] == 240 and lost["silent_s"] > 1000 and lost["turn_ended"] == "unknown"
    ev = S.detail(conn, a["id"])["events"]
    assert any("失联，租约过期，退回排队" in e["msg"] and "自领" in e["msg"] and "跑了 240 秒" in e["msg"] for e in ev)
    # 派单（优先级 1000）的失联标 dispatch
    b = _sub(conn, "h2", book="vol02")
    S.bump(conn, b["id"], 1000, "T") if hasattr(S, "bump") else _set(conn, "UPDATE job SET priority = 1000 WHERE id = ?", b["id"])
    j2, att2 = S.claim(conn, "cc-B-9", only=b["id"])
    _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att2["id"])
    S.reap(conn)
    assert _j.loads(S.detail(conn, b["id"])["attempts_rows"][0]["log_tail"])["lost"]["mode"] == "dispatch"


# ── 12-22：缺省走派单＋排满 N 分钟没派出去放给自领 ───────────────────────────────

def _age(conn, jid, minutes):
    _set(conn, "UPDATE job SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now','-' || ? || ' minutes') WHERE id = ?",
         minutes, jid)


def test_p1000_falls_back_to_self_claim_after_wait(conn):
    a = S.submit(conn, _spec("vol01"), "fa", by="A20", why="测", priority=1000)
    assert S.claim(conn, "w1") is None                  # 刚交：只接派单
    _age(conn, a["id"], 5)
    assert S.claim(conn, "w1") is None                  # 5 分钟还没到
    _age(conn, a["id"], 11)
    got = S.claim(conn, "w1")
    assert got is not None and got[0]["id"] == a["id"]  # 排满 10 分钟没派出去，自领可领


def test_p1000_dispatched_recently_not_stolen(conn):
    a = S.submit(conn, _spec("vol01"), "fb", by="A20", why="测", priority=1000)
    _age(conn, a["id"], 30)
    _set(conn, "INSERT INTO event (job_id, stage, level, msg) VALUES (?, 'dispatch', 'info', '派单 → cc-B-1')", a["id"])
    assert S.claim(conn, "w1") is None                  # 刚派出去（10 分钟内有 dispatch 事件）：不抢


def test_p1000_dispatch_only_never_falls_back(conn):
    a = S.submit(conn, {**_spec("vol01"), "dispatch_only": True}, "fc", by="A20", why="测", priority=1000)
    _age(conn, a["id"], 120)
    assert S.claim(conn, "w1") is None                  # 钉了 TARGET：排再久也不降


def test_p1000_fallback_switch_off(monkeypatch):
    monkeypatch.setattr(store_d1, "DISPATCH_WAIT_MIN", 0)
    assert store_d1._fallback_cond() == "0"


def test_default_submit_priority():
    import argparse
    from guji_manager.jobs import cli
    assert cli.submit_priority(argparse.Namespace(priority=None, self_claim=False)) == cli.DEFAULT_PRIORITY == 1000
    assert cli.submit_priority(argparse.Namespace(priority=None, self_claim=True)) == 100
    assert cli.submit_priority(argparse.Namespace(priority=10, self_claim=False)) == 10


# ── 12-22：自领机失联退避 ─────────────────────────────────────────────────────

from datetime import datetime, timedelta, timezone


def _row(now, mins_ago, outcome, job_id=1):
    return {"job_id": job_id, "outcome": outcome,
            "finished_at": (now - timedelta(minutes=mins_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")}


def test_backoff_decide():
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    lost3 = [_row(now, 30, "lost"), _row(now, 60, "lost"), _row(now, 90, "lost")]
    st = store_d1.backoff_decide(lost3, now)
    assert st and st["lost_n"] == 3 and st["until"] == now - timedelta(minutes=30) + timedelta(hours=4)
    assert store_d1.backoff_decide(lost3[:2], now) is None                       # 只 2 次
    assert store_d1.backoff_decide(lost3 + [_row(now, 100, "succeeded")], now) is None   # 窗口内有跑成
    old = [_row(now, 300, "lost"), _row(now, 330, "lost"), _row(now, 360, "lost")]
    assert store_d1.backoff_decide(old, now) is None                              # 4 小时已过
    spread = [_row(now, 30, "lost"), _row(now, 200, "lost"), _row(now, 400, "lost")]
    assert store_d1.backoff_decide(spread, now) is None                           # 不在同一个 2 小时内
    clr = (now - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert store_d1.backoff_decide(lost3, now, note=f"x [退避已解除@{clr}]") is None  # 解除后此前的失联不算
    assert store_d1.backoff_decide(lost3, now, n=0) is None


def _lost_attempts(conn, worker, n):
    for i in range(n):
        a = _sub(conn, f"b{worker}{i}", book=f"vol{i + 1:02d}")
        j, att = S.claim(conn, worker)
        _set(conn, "UPDATE attempt SET outcome = 'lost', finished_at = strftime('%Y-%m-%dT%H:%M:%fZ','now','-10 minutes') WHERE id = ?", att["id"])
        _set(conn, "UPDATE job SET status = 'failed' WHERE id = ?", j["id"])


def test_claim_backs_off_self_claim_machine(conn, monkeypatch):
    monkeypatch.setattr(store_d1, "BACKOFF_MIN_LEFT", 0)     # 下限另测
    _set(conn, "INSERT INTO machine (id, name, machine_uuid, env_kind, pool, enabled) VALUES ('wb','wb','u','claude-cloud','auto',1)")
    _lost_attempts(conn, "wb", 3)
    store_d1._backoff_cache.clear()
    _sub(conn, "bnew", book="vol09")
    spec_ok = S.claim(conn, "wb", seen={"session": "s", "done": 0})
    assert spec_ok is None                                                       # 退避：不领
    w = [x for x in S.workers(conn) if x["name"] == "wb"][0]
    assert "退避到" in (w["note"] or "")
    assert any(e["stage"] == "backoff" for e in conn.q("SELECT stage FROM event"))
    # 手动解除
    assert store_d1.machine_unbackoff(conn, "wb")
    store_d1._backoff_cache.clear()
    assert S.claim(conn, "wb") is not None
    # 其他机器不受影响
    store_d1._backoff_cache.clear()


def test_backoff_floor_keeps_min_self_claim(conn, monkeypatch):
    for m in ("wb", "o1", "o2"):
        _set(conn, "INSERT INTO machine (id, name, machine_uuid, env_kind, pool, enabled) VALUES (?,?,'u','claude-cloud','auto',1)", m, m)
        _set(conn, "INSERT INTO worker (name, state) VALUES (?, 'idle')", m)
    _lost_attempts(conn, "wb", 3)
    store_d1._backoff_cache.clear(); store_d1._floor_noted.clear()
    _sub(conn, "fl", book="vol09")
    # 在线自领机只有 3 台，扣掉 wb 剩 2 < 5：不退避，照常领，并记一条说明
    assert S.claim(conn, "wb") is not None
    assert any("不退避" in e["msg"] for e in conn.q("SELECT msg FROM event WHERE stage = 'backoff'"))
    # 下限放到 1：剩 2 ≥ 1，退避
    monkeypatch.setattr(store_d1, "BACKOFF_MIN_LEFT", 1)
    store_d1._backoff_cache.clear()
    _sub(conn, "fl2", book="vol10")
    assert S.claim(conn, "wb") is None


def test_backoff_counts_restart_after_release():
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    old = [_row(now, 300, "lost"), _row(now, 310, "lost"), _row(now, 320, "lost")]    # 退避早已结束
    assert store_d1.backoff_decide(old, now) is None
    assert store_d1.backoff_decide(old + [_row(now, 5, "lost")], now) is None          # 放出来后新失联 1 次，从头算


def test_p2000_hold_never_falls_back(conn):
    """暂缓（hold）＝优先级 2000：领单兜底只放 1000，2000 排再久自领也不领；lost 转 1000 不降它。"""
    a = S.submit(conn, _spec("vol01"), "hd", by="A20", why="测", priority=2000)
    _age(conn, a["id"], 600)
    assert S.claim(conn, "w1") is None
    assert S.get(conn, a["id"])["priority"] == 2000


def test_set_manager_min_only_queued_keeps_hash(conn):
    a = _sub(conn, "h1")
    assert S.set_manager_min(conn, a["id"], "0.0.0", 0, "GM2")
    g = S.get(conn, a["id"])
    assert g["spec"]["manager_min"] == "0.0.0" and int(g["spec"]["manager_min_n"]) == 0 and g["spec_hash"] == "h1"
    j, att = S.claim(conn, "w1")
    assert not S.set_manager_min(conn, j["id"], "0.8.101", 8101, "GM2")      # 已被领走：不动


# ── 12-23：同册抢单（派单器派出、还没被领走的单也算占用）────────────────────────────

def _dispatched(conn, jid, minutes_ago=0):
    _set(conn, "INSERT INTO event (job_id, stage, level, msg, at) VALUES (?, 'dispatch', 'info', '派单 → cc-B-1',"
               " strftime('%Y-%m-%dT%H:%M:%fZ','now','-' || ? || ' minutes'))", jid, minutes_ago)


def test_self_claim_skips_book_with_dispatched_unclaimed_sibling(conn):
    a = S.submit(conn, _spec("vol01"), "ha", by="A20", why="测", priority=1000)       # 派出去的那张
    b = S.submit(conn, _spec("vol01"), "hb", by="A20", why="测", priority=100)        # 同册自领单
    _dispatched(conn, a["id"], 1)
    assert S.claim(conn, "w1") is None                       # 同册有刚派出的单：不抢
    c = S.submit(conn, _spec("vol02"), "hc", by="A20", why="测", priority=100)        # 别的册不受影响
    got = S.claim(conn, "w1")
    assert got is not None and got[0]["id"] == c["id"]


def test_dispatched_job_itself_still_claimable_by_id(conn):
    a = S.submit(conn, _spec("vol01"), "hd", by="A20", why="测", priority=1000)
    b = S.submit(conn, _spec("vol01"), "he", by="A20", why="测", priority=1000)
    _dispatched(conn, a["id"], 1)
    _dispatched(conn, b["id"], 1)
    got = S.claim(conn, "cc-B-1", only=a["id"])
    assert got is not None and got[0]["id"] == a["id"]       # 指定单号（派单）自己那张能领


def test_hold_released_after_window(conn):
    a = S.submit(conn, _spec("vol01"), "hf", by="A20", why="测", priority=1000)
    b = S.submit(conn, _spec("vol01"), "hg", by="A20", why="测", priority=100)
    _dispatched(conn, a["id"], 11)                           # 派出去超过 10 分钟没被领走：放开
    got = S.claim(conn, "w1")
    assert got is not None and got[0]["id"] == b["id"]


def test_hold_switch_off(monkeypatch):
    monkeypatch.setattr(store_d1, "DISPATCH_HOLD_MIN", 0)
    assert store_d1._hold_cond() == "1"


def _sub2(conn, h, frm, book="vol01", pages="all"):
    return S.submit(conn, _spec(book, steps={"from": frm, "to": "glyph_final"}, pages=pages), h, by="A20", why="测")


def test_submit_supersedes_blocked_when_new_starts_earlier_or_same_and_covers_pages(conn):
    late = _sub2(conn, "hb1", "char_decide")                        # 旧单起步晚（被 basecheck 拦下）
    same = _sub2(conn, "hb1b", "border_detect")
    part = _sub2(conn, "hb1c", "char_decide", pages="3-5")
    other_book = _sub2(conn, "hb2", "char_decide", book="vol02")
    earlier_than_new = _sub2(conn, "hb3", "page_survey")            # 旧单起步比新单还早 → 不取代
    for j in (late, same, part, other_book, earlier_than_new):
        _set(conn, "UPDATE job SET status='blocked' WHERE id = ?", j["id"])
    new = _sub2(conn, "hb4", "border_detect")                       # 重交：起步改早
    assert new["status"] == "queued" and new["superseded"] == 3
    st = {k: S.get(conn, j["id"])["status"] for k, j in dict(late=late, same=same, part=part, ob=other_book, early=earlier_than_new).items()}
    assert st == {"late": "cancelled", "same": "cancelled", "part": "cancelled", "ob": "blocked", "early": "blocked"}
    ev = S.detail(conn, late["id"])["events"]
    assert any(f"已被新单 #{new['id']} 取代" in e["msg"] for e in ev)
    dup = _sub2(conn, "hb4", "border_detect")                       # 重复单不取代任何东西
    assert dup["status"] == "duplicate" and dup["superseded"] == 0


def test_partial_pages_new_job_does_not_supersede_whole_book_blocked(conn):
    whole = _sub2(conn, "hp1", "char_decide")
    _set(conn, "UPDATE job SET status='blocked' WHERE id = ?", whole["id"])
    new = _sub2(conn, "hp2", "border_detect", pages="3-5")
    assert new["superseded"] == 0 and S.get(conn, whole["id"])["status"] == "blocked"


def test_submit_does_not_touch_running_or_failed(conn):
    a = _sub(conn, "hc1")
    b = _sub(conn, "hc2", book="vol01")
    _set(conn, "UPDATE job SET status='failed' WHERE id = ?", a["id"])
    _set(conn, "UPDATE job SET status='running' WHERE id = ?", b["id"])
    _sub(conn, "hc3")
    assert S.get(conn, a["id"])["status"] == "failed"
    assert S.get(conn, b["id"])["status"] == "running"


def test_claim_prefers_same_book_id_not_same_volume_name(conn):
    """亲和按书 ID：本机上一单的书优先（它的中心库副本还在）；册号相同的别的书不算。"""
    old = S.submit(conn, _spec("vol01", ws_glob="aaaaaaaaaa-*"), "h1", by="A20", why="测")
    same = S.submit(conn, _spec("vol02", ws_glob="bbbbbbbbbb-*"), "h2", by="A20", why="测")
    j, _ = S.claim(conn, "w1", affinity="bbbbbbbbbb")
    assert j["id"] == same["id"] and j["book_id"] == "bbbbbbbbbb" != old["book_id"]
    j2, _ = S.claim(conn, "w2", affinity="vol01")          # 册号不再当亲和值：按先后领
    assert j2["id"] == old["id"]


def test_claim_same_book_preference_has_age_and_streak_limits(conn, tmp_path, monkeypatch):
    """同书优先不能饿着别的书：晚交超过窗口的不插队、高优先级先领、连续领满上限就让一次。"""
    from guji_manager.jobs import runner as R
    old = S.submit(conn, _spec("vol01", ws_glob="aaaaaaaaaa-*"), "h1", by="A20", why="测")
    late = S.submit(conn, _spec("vol02", ws_glob="bbbbbbbbbb-*"), "h2", by="A20", why="测")
    _set(conn, "UPDATE job SET created_at = strftime('%Y-%m-%dT%H:%M:%fZ','now','-2 hours') WHERE id = ?", old["id"])
    j, _ = S.claim(conn, "w1", affinity="bbbbbbbbbb")
    assert j["id"] == old["id"]                                     # 别的书早交了两小时：不让同书插队
    urgent = S.submit(conn, _spec("vol03", ws_glob="aaaaaaaaaa-*"), "h3", by="A20", why="测", priority=50)
    j, _ = S.claim(conn, "w2", affinity="bbbbbbbbbb")
    assert j["id"] == urgent["id"] != late["id"]                    # 优先级数字小的先领

    monkeypatch.setattr(R, "HOME", tmp_path)
    for _ in range(R.AFFINITY_MAX_STREAK - 1):
        R._remember_book("bbbbbbbbbb")
    assert R._last_book() == "bbbbbbbbbb"
    R._remember_book("bbbbbbbbbb")
    assert R._last_book() is None                                   # 连续满上限：不再优先
    R._remember_book("aaaaaaaaaa")
    assert R._last_book() == "aaaaaaaaaa"
