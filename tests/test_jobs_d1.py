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
    j2, att2 = S.claim(conn, "w2")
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
        _, att = S.claim(conn, f"w{i}")
        _set(conn, "UPDATE attempt SET lease_until = '2000-01-01T00:00:00.000Z' WHERE id = ?", att["id"])
        out = store_d1.reap(conn, free=1)
        if i < 3:
            assert out == [(a["id"], "queued")]
    assert out == [(a["id"], "failed")]
    assert "失联 4 次" in S.get(conn, a["id"])["error"]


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


def test_claim_heavy_row_segment_only_w2_pool(conn, monkeypatch):
    """含 row_segment 的 rerun/ab 单只派 w2- 池；不含的、非 rerun 的照旧谁都领（12-08）。"""
    monkeypatch.delenv("GUJI_JOBS_HEAVY_POOL", raising=False)
    cases = {  # 书 → steps
        "h1": {"from": None, "to": None},                       # 整条
        "h2": {"from": "border_detect", "to": "row_segment"},
        "h3": {"from": "column_band", "to": "cell_shrink"},
        "h4": {"from": "glyph_match", "to": None},              # 12-08 全唐文 glyph_match→尾：旧池白跑，也算重型
    }
    ids = {}
    for i, (h, st) in enumerate(cases.items()):
        ids[h] = S.submit(conn, _spec(f"b{i}", steps=st), h, by="A20", why="测")["id"]
    light = {"from": "cell_traits", "to": None}
    ids["l"] = S.submit(conn, _spec("b9", steps=light), "hl", by="A20", why="测")["id"]
    got = S.claim(conn, "worker-7")                                   # 旧池：只能领不含 row_segment 的
    assert got[0]["id"] == ids["l"]
    assert S.claim(conn, "worker-8") is None
    j, _ = S.claim(conn, "w2-3")
    assert j["id"] == ids["h1"]
    monkeypatch.setenv("GUJI_JOBS_HEAVY_POOL", "")                    # 空串＝本机什么都领
    assert S.claim(conn, "worker-8")[0]["id"] == ids["h2"]
    monkeypatch.delenv("GUJI_JOBS_HEAVY_POOL")
    assert S.claim(conn, "worker-8") is None
    assert S.claim(conn, "w2-4")[0]["id"] == ids["h3"]
    assert S.claim(conn, "w2-5")[0]["id"] == ids["h4"]


def test_claim_bench_roundcheck_only_w2_pool(conn, monkeypatch):
    """bench／roundcheck 单整单算重型，只派 w2- 池（12-08 Book 第 7 轮）；其余 kind 照旧。"""
    monkeypatch.delenv("GUJI_JOBS_HEAVY_POOL", raising=False)
    light = {"from": "cell_traits", "to": None}
    ids = {}
    for i, k in enumerate(("bench", "roundcheck", "eval")):
        j = S.submit(conn, _spec(f"b{i}", steps=light), f"hk{i}", by="A20", why="测")
        _set(conn, "UPDATE job SET kind = ?1 WHERE id = ?2", k, j["id"])   # 绕过各 kind 的 spec 校验，只测领单过滤
        ids[k] = j["id"]
    assert S.claim(conn, "worker-7")[0]["id"] == ids["eval"]          # 旧池只能领非重型
    assert S.claim(conn, "worker-7") is None
    got = {S.claim(conn, "w2-1")[0]["id"], S.claim(conn, "w2-2")[0]["id"]}
    assert got == {ids["bench"], ids["roundcheck"]}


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


def test_lost_streak_backoff(conn, monkeypatch):
    """连续失联 3 次的机器退避：不领新单、看板写明；退避过了放一单探路；成功清零（12-11 cc- 云机冻结白跑）。"""
    store_d1._BACKOFF.clear()
    _lose(conn, "cc-X-1", 3, hours_ago=0.1)
    _sub(conn, "later", book="lb-new")
    store_d1._BACKOFF.clear()
    assert S.claim(conn, "cc-X-1", seen={"session": None, "done": 0}) is None
    w = [w for w in S.workers(conn) if w["name"] == "cc-X-1"][0]
    assert "连续失联 3 次" in (w["note"] or "")
    assert S.claim(conn, "cc-X-2") is not None                      # 别的机器不受影响
    store_d1._BACKOFF.clear()
    assert S.claim(conn, "cc-X-1", only=None) is None
    # 退避时长按 1 小时算（封顶 4 小时），失联在 5 小时前 → 放一单探路
    _set(conn, "UPDATE attempt SET finished_at = strftime('%Y-%m-%dT%H:%M:%fZ','now','-5 hours') WHERE worker = 'cc-X-1'")
    store_d1._BACKOFF.clear()
    _sub(conn, "probe", book="lb-probe")
    assert S.claim(conn, "cc-X-1") is not None


def test_lost_streak_reset_by_success_and_off_switch(conn, monkeypatch):
    store_d1._BACKOFF.clear()
    _lose(conn, "cc-Y-1", 2)
    _sub(conn, "ok1", book="ok-b")
    j, att = S.claim(conn, "cc-Y-1")                                # 只失联 2 次：还能领
    S.finish(conn, j["id"], att["id"], "succeeded")
    _lose(conn, "cc-Y-1", 2)
    store_d1._BACKOFF.clear()
    _sub(conn, "ok2", book="ok-c")
    assert S.claim(conn, "cc-Y-1") is not None                      # 成功后只失联 2 次，不算连续 3
    _lose(conn, "cc-Z-1", 3)
    _sub(conn, "ok3", book="ok-d")
    store_d1._BACKOFF.clear()
    monkeypatch.setattr(store_d1, "LOST_STREAK", 0)                 # 关闭开关
    assert S.claim(conn, "cc-Z-1") is not None




def test_cloud_heavy_tier(conn, monkeypatch):
    """云机（provider=anthropic）刚失联过、近 2h 没成功：不领重型单；成一单轻单后再放（12-11）。"""
    store_d1._BACKOFF.clear()
    monkeypatch.delenv("GUJI_JOBS_HEAVY_POOL", raising=False)
    conn.batch([("INSERT INTO machine (id, name, machine_uuid, env_kind, provider, caps, pool, enabled) VALUES ('cc-T-1','cc-T-1','u','claude-cloud','anthropic','[\"heavy\"]','heavy',1)", [])])
    _lose(conn, "cc-T-1", 1)                                             # 近 2h 一次失联、无成功
    _set(conn, "UPDATE job SET status = 'cancelled' WHERE status = 'queued'")   # 失联退回的那条先撤掉
    store_d1._BACKOFF.clear()
    S.submit(conn, _spec("hb", steps={"from": None, "to": None}), "hv", by="A20", why="测")
    assert S.claim(conn, "cc-T-1") is None                                # 重型不给
    S.submit(conn, _spec("lb", steps={"from": "cell_traits", "to": None}), "lt", by="A20", why="测")
    j, att = S.claim(conn, "cc-T-1")                                      # 轻单给
    S.finish(conn, j["id"], att["id"], "succeeded")
    store_d1._BACKOFF.clear()
    assert S.claim(conn, "cc-T-1") is not None                            # 成功后放重型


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
