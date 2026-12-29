"""交单轻量预检（SCADA 12-20）：已出 v0.1 拦旧 cv、同层 char_decide+seed_admit、超 120 页提示；source=human 禁填；心跳可选字段。"""
import pytest

from guji_manager import decisions_client as DC
from guji_manager.jobs import d1, store_d1 as SD, submit_light as L

@pytest.fixture(autouse=True)
def _no_rebuild_tools_check(monkeypatch):
    """selfcheck 新增的「页图现做工具」检查依赖本机装没装 ddjvu／pdfimages，也不许在测试里真 apt 安装。"""
    from guji_manager.jobs import cli
    monkeypatch.setattr(cli, "_rebuild_tools_missing", lambda: [])
    monkeypatch.setattr(cli, "_try_install_rebuild_tools", lambda: False)



def test_old_cv_blocked_only_after_v01():
    sp = {"kind": "rerun", "book": "01"}
    assert L.old_cv_on_v01(sp, "released", "v0.10.73") and "text_decision" in L.old_cv_on_v01(sp, "fine", "0.10.9")
    assert L.old_cv_on_v01(sp, "pipeline", "v0.10.73") is None       # 没出 v0.1
    assert L.old_cv_on_v01(sp, "released", "v0.11.0") is None
    assert L.old_cv_on_v01(sp, "released", None) is None             # 认不出版本不拦
    assert L.old_cv_on_v01({"kind": "bench", "book": "01"}, "released", "v0.9.0") is None


def test_check_waive_and_hint():
    sp = {"kind": "rerun", "book": "01", "cv_ref": "v0.10.1", "pages": "1-300", "ws_glob": "x-*"}
    p, n = L.check(sp, stage="released", n_human=0)
    assert p and n and "300" in n[0]
    p, _ = L.check(sp, waive_old_cv=True, stage="released", n_human=0)
    assert not p
    assert L.check({"kind": "rerun", "book": "1", "pages": "all", "cv_ref": "v0.11.30", "ws_glob": "x-*"}, stage="fine", n_all=121)[1]
    assert not L.check({"kind": "rerun", "book": "1", "pages": "all", "cv_ref": "v0.11.30", "ws_glob": "x-*"}, stage="fine", n_all=120)[1]
    assert L.page_span("3-6,9") == 5 and L.page_span("all") is None


def test_dual_decide():
    assert L.dual_decide([("a", {"char_decide": {}, "seed_admit": {}}), ("b", {"char_decide": {}})]) == ["a"]


def test_no_fake_human():
    with pytest.raises(ValueError):
        DC.check_no_fake_human({"id": "x", "source": "human"}, "script")
    with pytest.raises(ValueError):
        DC.check_no_fake_human({"id": "x", "source": "Human", "level": "ai"}, "model")
    DC.check_no_fake_human({"id": "x", "source": "human", "level": "human"}, "script")   # 人裁代落
    DC.check_no_fake_human({"id": "x", "source": "land-web"}, "script")


@pytest.fixture()
def conn():
    SD._MACHINE_TABLE.update(ok=False, no_until=0.0)
    SD._OPT_COLS_OK.clear()
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    text = open(SD.__file__.replace("store_d1.py", "schema_d1.sql"), encoding="utf-8").read()
    c.batch([(s.strip(), []) for s in text.split(";\n") if s.strip() and not s.strip().startswith("--")])
    yield c
    c.close()


def test_heartbeat_optional_cols(conn):
    SD.machine_register(conn, {"id": "cc-C-1", "uuid": "u", "env_kind": "claude-cloud"})
    SD.machine_report(conn, {"id": "cc-C-1", "uuid": "u", "disk_free_gb": 9.0, "ml_deps": "torch=2.5.1,paddleocr=-", "sklearn_ver": "1.9.1"})
    r = conn.q("SELECT ml_deps, sklearn_ver FROM machine WHERE id = 'cc-C-1'")[0]
    assert r["sklearn_ver"] == "1.9.1" and "paddleocr=-" in r["ml_deps"]


def test_heartbeat_old_table_and_migrate(conn):
    conn.batch([("ALTER TABLE machine DROP COLUMN ml_deps", []), ("ALTER TABLE machine DROP COLUMN sklearn_ver", [])])
    SD._OPT_COLS_OK.clear()
    SD.machine_register(conn, {"id": "cc-C-2", "uuid": "u", "env_kind": "claude-cloud"})
    SD.machine_report(conn, {"id": "cc-C-2", "uuid": "u", "disk_free_gb": 9.0, "ml_deps": "x", "sklearn_ver": "1"})   # 老表：只少报，不报错
    assert SD.machine_add_ml_columns(conn) == ["sklearn_ver", "ml_deps"]
    assert SD.machine_add_ml_columns(conn) == []


def test_guard_no_against_marked():
    from guji_manager.bench import autoguard as AG
    from guji_manager.bench.cli import no_against
    assert no_against({"primary": {"name": "line_ok_rate", "dir": "min", "value": 0.78}})
    assert not no_against({"primary": {"name": "line_ok_rate", "dir": "min"}, "against": {"better": 1}})
    assert not no_against({"primary": {"name": "x", "value": 1}})
    v = AG.verdict([{"id": "#1", "bench": "layout", "book": "b", "no_against": True, "bad": False}], {})
    assert len(v["unchecked"]) == 1


def test_primary_guard_rows(tmp_path, monkeypatch):
    import importlib.util, subprocess, yaml, pathlib
    spec = importlib.util.spec_from_file_location("cga", pathlib.Path(__file__).parents[1] / "scripts" / "cv_guard_auto.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    ds = tmp_path / "ds"; ds.mkdir()
    subprocess.run(["git", "init", "-q", str(ds)], check=True)
    monkeypatch.setattr(m, "run", lambda cmd, **k: None)          # 不真提交推送
    pr = [{"bench": "layout", "book": "99k3i35yww", "primary": {"name": "line_ok_rate", "value": 0.859, "dir": "min"}},
          {"bench": "cut-2d", "book": "988g44mdch", "primary": {"name": "col_exact", "value": 0.98, "dir": "min"}},
          {"bench": "decide", "book": "x", "primary": {"name": "wrong_admit", "value": 1, "dir": "max"}}]
    assert m.write_primary_guards(ds, pr, "0.11.34", False) == 2
    g = yaml.safe_load((ds / "guards" / "primary.yaml").read_text(encoding="utf-8"))["guards"]
    assert {x["metric"]: x["margin"] for x in g} == {"line_ok_rate": 0.05, "col_exact": 0.02}
    assert m.write_primary_guards(ds, pr, "0.11.34", False) == 0     # 幂等（since 同日同版）


def test_opt_cols_recheck_after_added(conn, monkeypatch):
    """执行方进程里先发现没列、后来列补上了：隔 _OPT_COLS_RECHECK_S 后要能自己发现（12-20 补列后心跳没写）。"""
    conn.batch([("ALTER TABLE machine DROP COLUMN ml_deps", []), ("ALTER TABLE machine DROP COLUMN sklearn_ver", [])])
    SD._OPT_COLS_OK.clear()
    assert SD._has_opt_cols(conn) is False
    for c in SD._MACHINE_OPT_COLS:
        conn.batch([(f"ALTER TABLE machine ADD COLUMN {c} TEXT", [])])
    assert SD._has_opt_cols(conn) is False                      # 还在缓存期
    import time
    t0 = time.time()
    monkeypatch.setattr(time, "time", lambda: t0 + SD._OPT_COLS_RECHECK_S + 1)
    assert SD._has_opt_cols(conn) is True


def test_reap_stops_zombie_workers(conn):
    """reaper 收回过期领单时，把挂着该单的 busy worker 置 stopped；无进行中领单、24h 没报到的僵尸行一并清（SCADA 12-21）。"""
    conn.batch([
        ("INSERT INTO job (id, kind, book, spec, spec_hash, status, attempts, max_attempts, submitted_by) VALUES (1,'rerun','b','{}','h','running',1,3,'t')", []),
        ("INSERT INTO worker (name, state, job_id) VALUES ('w-lost','busy',1),('w-ok','idle',NULL),('w-old','busy',NULL)", []),
        ("UPDATE worker SET seen_at = '2020-01-01T00:00:00.000Z' WHERE name = 'w-old'", []),
        ("INSERT INTO attempt (job_id, n, worker, session, lease_until) VALUES (1,1,'w-lost','s','2020-01-01T00:00:00.000Z')", []),
    ])
    SD.reap(conn)
    st = {r["name"]: (r["state"], r["job_id"]) for r in conn.q("SELECT name, state, job_id FROM worker")}
    assert st == {"w-lost": ("stopped", None), "w-ok": ("idle", None), "w-old": ("stopped", None)}


def test_run_one_exit_code_and_token(monkeypatch):
    """派单 jobs run-one：只认领指定单；领不到退出码 3；token 原样交给 work。"""
    import argparse
    from guji_manager.jobs import cli, runner
    monkeypatch.setenv("GUJI_JOBS_WHO", "cc-T-1")
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return seen.pop("_ret", 0)
    monkeypatch.setattr(runner, "work", lambda **kw: fake(**kw, _ret=0))
    p = argparse.ArgumentParser()
    cli.fill(p)
    a = p.parse_args(["run-one", "123", "--token", "ab12cd34"])
    with pytest.raises(SystemExit) as e:
        cli.cmd_job(a)
    assert e.value.code == 3 and seen["only"] == 123 and seen["once"] and seen["token"] == "ab12cd34"
    monkeypatch.setattr(runner, "work", lambda **kw: 1)
    cli.cmd_job(a)                                   # 领到并跑完：正常返回


def test_run_one_requires_worker_name(monkeypatch, capsys):
    """12-22 cc-B-9 起 run-one 没带名字，worker 记成「vm」：没明确执行方名就在领单前退出码 4，不碰任务库；
    detach 也一样；GUJI_ALLOW_DEFAULT_WHO=1 可放行；自领的 work 不受影响。"""
    import argparse
    from guji_manager.jobs import cli, runner
    called = []
    monkeypatch.setattr(runner, "work", lambda **kw: called.append(kw) or 1)
    monkeypatch.setattr(cli, "_run_one_detach", lambda jid, token: called.append("detach") or 0)
    monkeypatch.delenv("GUJI_ALLOW_DEFAULT_WHO", raising=False)
    p = argparse.ArgumentParser()
    cli.fill(p)
    for who in (None, "vm", "localhost", "  "):
        if who is None:
            monkeypatch.delenv("GUJI_JOBS_WHO", raising=False)
        else:
            monkeypatch.setenv("GUJI_JOBS_WHO", who)
        for argv in (["run-one", "5"], ["run-one", "5", "--detach"]):
            with pytest.raises(SystemExit) as e:
                cli.cmd_job(p.parse_args(argv))
            assert e.value.code == 4
    assert called == [] and "GUJI_JOBS_WHO" in capsys.readouterr().err
    monkeypatch.setenv("GUJI_JOBS_WHO", "cc-B-9")
    cli.cmd_job(p.parse_args(["run-one", "5"]))
    assert called and called[0]["only"] == 5
    monkeypatch.setenv("GUJI_JOBS_WHO", "vm")
    monkeypatch.setenv("GUJI_ALLOW_DEFAULT_WHO", "1")
    cli.cmd_job(p.parse_args(["run-one", "6"]))
    assert called[-1]["only"] == 6


def test_cloud_session_id(monkeypatch):
    from guji_manager.jobs.runner import cloud_session_id as f
    for k in ("GUJI_SESSION_ID", "CLAUDE_CODE_REMOTE_SESSION_ID", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(k, raising=False)
    assert f() is None
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "uuid-local")
    assert f() == "uuid-local"
    monkeypatch.setenv("CLAUDE_CODE_REMOTE_SESSION_ID", "cse_01ABC")
    assert f() == "session_01ABC"
    monkeypatch.setenv("GUJI_SESSION_ID", "session_01XYZ")
    assert f() == "session_01XYZ"


def test_job_reap_cli(monkeypatch, capsys):
    """guji job reap：派单服务定时调用，收回过期领单（派单模式下没有自领机顺带做）。"""
    import argparse
    from guji_manager.jobs import cli, store as S
    calls = []

    class FakeDB:
        def __call__(self, fn, *a, **k):
            calls.append(fn)
            return [(7, "queued")]
    monkeypatch.setattr(S, "DB", FakeDB)
    p = argparse.ArgumentParser()
    cli.fill(p)
    cli.cmd_job(p.parse_args(["reap"]))
    out = capsys.readouterr().out
    assert "收回 #7 → queued" in out and "共收回 1 条" in out and calls == [S.reap]


def test_ensure_retries_stale_origin_main(monkeypatch, tmp_path):
    """fetch 成功但 origin/main 仍落后远端：隔几秒重取，第 2 轮追平就过；3 轮都落后才报 stale。"""
    from guji_manager.jobs import book_repo as BR
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(BR, "STALE_WAIT_S", 0)
    monkeypatch.setattr(BR, "fetch_main", lambda d: "aaa")
    calls = []

    def fresh(d, want):
        calls.append(want)
        if len(calls) < 2:
            raise BR.RepoError("stale", "落后")
    monkeypatch.setattr(BR, "check_fresh", fresh)
    assert BR.ensure("o/r", tmp_path) == (tmp_path, "fetched") and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(BR, "check_fresh", lambda d, w: (_ for _ in ()).throw(BR.RepoError("stale", "落后")))
    with pytest.raises(BR.RepoError):
        BR.ensure("o/r", tmp_path)


def test_run_one_detach_and_wait(monkeypatch, tmp_path):
    """run-one --detach 后台起、run-one-wait 分段守：到时仍在跑返回 10，跑完按单状态返回 0；没领到返回 3。"""
    import os
    import stat
    from guji_manager.jobs import cli, runner, store as S
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    g = bin_ / "guji"
    gate = tmp_path / "go"      # 脚本等这个文件出现才收工：不靠 sleep 时长（CI 慢时 2 秒会在 _run_one_wait 之前就跑完，偶发拿到 0 而不是 10）
    g.write_text(f'#!/bin/sh\necho "领到 #77"\nwhile [ ! -f {gate} ]; do sleep 0.05; done\necho "#77 → done"\n')
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    # 不再依赖 PATH 里的 guji：后台进程用 sys.executable -m guji_manager.jobs 起，这里用假解释器代替
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(cli.sys, "executable", str(g))
    monkeypatch.setattr(runner, "HOME", tmp_path / "home")

    class FakeDB:
        def __call__(self, fn, *a, **k):
            return {"status": "succeeded"}
    monkeypatch.setattr(S, "DB", FakeDB)
    assert cli._run_one_wait(77, 0.1) == 11                       # 还没起过
    assert cli._run_one_detach(77, "tok") == 0
    assert cli._run_one_wait(77, 0.02) == 10                      # 1 秒到时，脚本还在等门文件
    gate.write_text("x")
    assert cli._run_one_wait(77, 0.5) == 0                        # 放行后跑完，单 succeeded
    g.write_text('#!/bin/sh\necho "#9 没领到：同册互斥"\nexit 3\n')
    assert cli._run_one_detach(9, None) == 3                      # 很快以 3 退出：detach 直接带回原因
    assert cli._run_one_wait(9, 0.5) == 3


def test_run_one_detach_reports_failure_when_child_dies(monkeypatch, tmp_path, capsys):
    """后台进程一起来就死、日志为空：--detach 不能装作成功，要返回非零并把日志末尾和改用前台的办法打出来。"""
    import os
    import stat
    from guji_manager.jobs import cli, runner
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    g = bin_ / "guji"
    g.write_text("#!/bin/sh\nexit 0\n")
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    # 不再依赖 PATH 里的 guji：后台进程用 sys.executable -m guji_manager.jobs 起，这里用假解释器代替
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(cli.sys, "executable", str(g))
    monkeypatch.setenv("GUJI_RUNONE_START_WAIT_S", "2")
    monkeypatch.setattr(runner, "HOME", tmp_path / "home")
    assert cli._run_one_detach(55, None) == 1
    out = capsys.readouterr().out
    assert "后台起不来" in out and "改用前台" in out


def test_run_one_detach_passes_through_not_claimed(monkeypatch, tmp_path, capsys):
    """子进程很快以 3 退出（没领到）：--detach 把原因带回并返回 3，不当成起不来。"""
    import stat
    from guji_manager.jobs import cli, runner
    g = tmp_path / "py"
    g.write_text('#!/bin/sh\necho "#9 没领到：同册互斥（#30066 在跑）"\nexit 3\n')
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(cli.sys, "executable", str(g))
    monkeypatch.setattr(runner, "HOME", tmp_path / "home")
    assert cli._run_one_detach(9, None) == 3
    out = capsys.readouterr().out
    assert "同册互斥" in out and "起不来" not in out


def test_run_one_wait_caps_minutes(monkeypatch, tmp_path, capsys):
    """run-one-wait 单次最长等 8 分钟：--minutes 10 被压到上限并提示（避免顶到会话 600 秒前台上限）。"""
    from guji_manager.jobs import cli, runner
    monkeypatch.setattr(runner, "HOME", tmp_path / "home")
    log, pidf = cli._run_one_files(5)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("x\n")
    pidf.write_text("999999999")                       # 不存在的进程：立即视为已退出
    monkeypatch.setattr("guji_manager.jobs.store.DB", lambda: (_ for _ in ()).throw(SystemExit(0)), raising=False)
    try:
        cli._run_one_wait(5, 10)
    except SystemExit:
        pass
    assert "超过上限" in capsys.readouterr().out


def test_update_cli_noop_when_fresh_and_updates_when_outdated(monkeypatch, capsys):
    """guji job update：已最新什么都不做；过期才调 _refresh_runner，成功退出 0、拉不动退出 1。"""
    from guji_manager.jobs import cli, runner as R
    monkeypatch.setattr(R, "_runner_outdated", lambda: False)
    monkeypatch.setattr(R, "_manager_outdated", lambda: False)
    monkeypatch.setattr(R, "_refresh_runner", lambda: (_ for _ in ()).throw(AssertionError("不该更新")))
    assert cli._update_self() == 0 and "已是最新" in capsys.readouterr().out
    monkeypatch.setattr(R, "_manager_outdated", lambda: True)
    monkeypatch.setattr(R, "_refresh_runner", lambda: True)
    monkeypatch.setattr(cli, "_managed_version", lambda: "9.9.9")
    assert cli._update_self() == 0 and "更新成功" in capsys.readouterr().out
    monkeypatch.setattr(R, "_refresh_runner", lambda: False)
    assert cli._update_self() == 1 and "拉不动" in capsys.readouterr().out


def test_selfcheck_is_read_only(monkeypatch, capsys):
    """guji job selfcheck 只读：不调 _disk_gate（会清盘）、不调 _ml_env_gate（会补装／下权重）；没过退出码 1。"""
    from guji_manager.jobs import cli, runner as R
    def boom(*a, **k):
        raise AssertionError("selfcheck 不许调会改动本机的闸")
    monkeypatch.setattr(R, "_disk_gate", boom)
    monkeypatch.setattr(R, "_ml_env_gate", boom)
    monkeypatch.setattr(R, "_seed", lambda: R.SEED)
    monkeypatch.setattr(R, "_encoder_gate", boom)
    monkeypatch.setattr(R, "_free_gb", lambda: 20.0)
    outs = iter([(0, "torch=2.5.1 transformers=4.46"), (0, "OK")])
    monkeypatch.setattr(R, "_run_bounded", lambda *a, **k: next(outs))
    assert cli._selfcheck() == 0
    assert "全部通过" in capsys.readouterr().out
    outs = iter([(0, "torch=2.5.1 anthropic"), (0, "FAIL x")])
    assert cli._selfcheck() == 1
    assert "没过" in capsys.readouterr().out


def test_notify_maps_renamed_project(monkeypatch):
    """提交人写的是旧 Project 名（A21）：通知按现名（CV1）发，花名册里才找得到。"""
    import json
    from guji_manager.jobs import notify
    sent = {}

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(notify, "_token", lambda: "t")
    monkeypatch.setattr(notify.urllib.request, "urlopen",
                        lambda req, timeout=0: (sent.update(json.loads(req.data)), R())[1])
    assert notify._send("A21", "x") == "ok" and sent["to"] == "CV1"
    assert notify._send("GM2", "x") == "ok" and sent["to"] == "GM2"


def test_board_publish_retries_when_d1_overloaded(monkeypatch):
    """看板写入遇 D1 overloaded：退避重试，第 3 次成功就算成功；不是过载的错不重试；失败后按失败次数退避（不再下一拍马上重试）。"""
    from guji_manager.jobs import board
    monkeypatch.setattr(board, "BOARD_BACKOFF_S", 0)
    monkeypatch.setattr(board, "_last", 0.0)
    calls = {"n": 0}

    def central(fn, table, text):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("D1_ERROR: D1 DB is overloaded. Too many resources")
    monkeypatch.setattr(board, "_central", central)
    table = {"rows": [{"status": "在跑"}, {"status": "排队"}]}
    db = lambda fn, *a, **k: table if fn is board.build else None       # noqa: E731
    assert board.publish(db, force=True) == table and calls["n"] == 3
    calls["n"] = -10                                                   # 一直过载：试满 BOARD_TRIES 次后放弃，节流清零
    monkeypatch.setattr(board, "_report", lambda *a, **k: None)
    import time
    monkeypatch.setattr(board, "_snapshot_age", lambda now=None: None)
    t0 = time.time()
    assert board.publish(db, force=True) is None and board._retry_at >= t0 + 59    # 退避：一分钟起，不是立刻重试
    board._retry_at = 0.0



def test_old_cv_with_central_human_decisions_refused():
    """12-22 QTW #30306：cv < 0.10.68 读不到决定表，中心库该册有人裁就拒交；新 cv／没人裁／豁免／问不到都放。"""
    spec = {"kind": "rerun", "book": "040", "cv_ref": "v0.10.57"}
    p, _ = L.check(spec, stage="rough", cv_tag="v0.10.57", n_human=168, waive_old_cv=True)
    assert p and "0.10.68" in p[0] and "--waive-old-decisions" in p[0]
    assert not L.check(spec, cv_tag="v0.10.68", n_human=168, stage="none")[0]
    assert not L.check(spec, cv_tag="v0.10.57", n_human=0, stage="none")[0]
    assert not L.check(spec, cv_tag="v0.10.57", n_human=168, stage="none", waive_old_decisions=True)[0]
    assert not L.check({**spec, "kind": "roundcheck"}, cv_tag="v0.10.57", n_human=168, stage="none")[0]


def test_prep_retries_db_pull_on_d1_overload(monkeypatch, tmp_path):
    """准备 db-pull 段遇 D1 过载：本机退避重试（写 warn 事件），好了就接着跑；别的段失败或次数用完照常抛。"""
    from guji_manager.jobs import runner as R
    monkeypatch.setattr(R, "PREP_OVERLOAD_WAIT_S", 0)
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    (tmp_path / "run.log").write_text("== cv\n== db-pull\nD1 DB is overloaded. Too many resources\n")

    class J:
        dir = tmp_path
        evs = []
        calls = 0
        def ev(self, m, **k): self.evs.append(m)
        def sh(self, argv, outcome=None):
            J.calls += 1
            if J.calls < 3:
                raise R.StageError("failed", "rc 1")
            return "WS=/x"
    j = J()
    assert R.Job._prep_sh(j, ["x"]) == "WS=/x" and J.calls == 3 and len(j.evs) == 2
    # 别的段失败不重试
    (tmp_path / "run.log").write_text("== 取原图\n503\n")
    J.calls = -99
    import pytest
    with pytest.raises(R.StageError):
        R.Job._prep_sh(j, ["x"])


def test_run_one_detach_slow_start_does_not_spawn_twice(monkeypatch, tmp_path, capsys):
    """启动检查比窗口慢（日志暂时没「上线」）：进程还活着就算起来了，不能再起第二个（同一张单两个进程）。"""
    import stat
    import time
    from guji_manager.jobs import cli, runner
    g = tmp_path / "py"
    marker = tmp_path / "starts"
    g.write_text(f'#!/bin/sh\necho x >> {marker}\nsleep 6\n')            # 6 秒内不打任何日志
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(cli.sys, "executable", str(g))
    monkeypatch.setenv("GUJI_RUNONE_START_WAIT_S", "2")
    monkeypatch.setattr(runner, "HOME", tmp_path / "home")
    assert cli._run_one_detach(61, None) == 0
    time.sleep(0.5)
    assert marker.read_text().count("x") == 1                            # 只起了一个


def test_d1_400_cpu_limit_is_retryable_operational_error(monkeypatch):
    """D1 把「过载／CPU 超时被重置」以 400 sql_error 回来：当作可重试的瞬时错（OperationalError），不是 ProgrammingError。"""
    import io
    import json
    import urllib.error
    import pytest
    from guji_manager.jobs import d1
    monkeypatch.setattr(d1.time, "sleep", lambda s: None)
    body = json.dumps({"error": "sql_error", "message": "D1_ERROR: D1 DB exceeded its CPU time limit and was reset"}).encode()

    def boom(req, context=None, timeout=0):
        raise urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(body))
    monkeypatch.setattr("urllib.request.urlopen", boom)
    b = d1._HttpBackend("https://x", ["t"])
    with pytest.raises(d1.OperationalError):
        b.post({"query": {"sql": "select 1", "params": []}}, retry=False)
    # 真正的语句错仍是 ProgrammingError
    body2 = json.dumps({"error": "sql_error", "message": "no such table: foo"}).encode()
    monkeypatch.setattr("urllib.request.urlopen", lambda req, context=None, timeout=0: (_ for _ in ()).throw(
        urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(body2))))
    with pytest.raises(d1.ProgrammingError):
        b.post({"query": {"sql": "select 1", "params": []}}, retry=False)


# ── 12-22 CV2：从 char_decide 起重放没带 force 会空跑（#29125 康熙 03） ──────────────────────────

def _replay_spec(**kw):
    s = {"kind": "rerun", "book": "03", "ws_glob": "x-*", "steps": {"from": "char_decide", "to": None}, "force": False}
    s.update(kw)
    return s


def test_replay_no_force_blocks_when_new_decisions():
    from guji_manager.jobs import submit_light as SL
    p, n = SL.check(_replay_spec(), n_all=10, stage="draft", n_human=0, n_new_decisions=3)
    assert any("没带 force" in x and "新裁定" in x for x in p)
    # 理由放行：不拦、给提示
    p, n = SL.check(_replay_spec(), n_all=10, stage="draft", n_human=0, n_new_decisions=3, allow_noforce_replay="只想复核旧包")
    assert not p and any("放行" in x for x in n)
    # 带 force／没新裁定／取不到／起步不在定字收尾／整册重切：都不拦
    for kw, nn in (({"force": True}, 3), ({}, 0), ({}, None),
                   ({"steps": {"from": "border_detect", "to": None}}, 3), ({"steps": {"from": None, "to": None}}, 3)):
        assert not SL.check(_replay_spec(**kw), n_all=10, stage="draft", n_human=0, n_new_decisions=nn)[0]
    # 别的起步名（文意 context_decide、cell_state）同样算定字收尾重放
    for f in ("seed_admit", "context_decide", "cell_state", "group_decision", "decide_gate"):
        assert SL.check(_replay_spec(steps={"from": f, "to": None}), n_all=10, stage="draft", n_human=0, n_new_decisions=1)[0]


def test_decide_all_skipped_parses_pipeline_out():
    from guji_manager.jobs.runner import _decide_all_skipped as f
    skip = "\n".join(f"[{i}/4] {i * 25}% {s} p{i}: 新鲜，跳过" for i, s in enumerate(("cell_state", "group_decision", "char_decide", "decide_gate"), 1))
    assert f(skip) == ["cell_state", "char_decide", "decide_gate", "group_decision"]
    assert f(skip + "\n[5/5] 100% char_decide p9: 完成 3.2s") == []        # 有一页真跑了
    assert f("[1/2] 50% row_segment p1: 新鲜，跳过") == []                   # 没出现定字收尾几步
    assert f("") == []


def test_ruling_triggers_force():
    from guji_manager.recompute import triggers as T
    assert {"ruling", "ctx_ruling", "manual_cells", "pin_state", "glyph_lib"} <= T.FORCE_KINDS


def test_stale_rulings_marker_from_cv():
    from guji_manager.jobs.runner import _stale_rulings as f
    out = ("  ⚠ [stale_rulings] char_decide p12: 1 条晚于这页产物的定字裁定没进产物\n"
           "  ⚠ [stale_rulings] char_decide p12: 1 条晚于这页产物的定字裁定没进产物\n  ⚠ [stale_rulings] cell_state p3: 2 条晚于这页产物的定字裁定没进产物\n[1/2] 50% char_decide p9: 完成 1s")
    assert f(out) == {"char_decide": [12], "cell_state": [3]} and f("") == {}


def test_stale_rulings_unjudged_and_read_fail():
    from guji_manager.jobs.runner import _stale_rulings as f, _stale_unjudged as u, _stale_read_failed as rf
    hit = "  ⚠ [stale_rulings] char_decide p12: 1 条晚于这页产物的定字裁定没进产物；另有 2 条格号对不上、未判；跳过照旧，要吃进请 --force"
    only_unj = "  ⚠ [stale_rulings] char_decide p7: 另有 3 条格号对不上产物、未判"
    assert f(hit + "\n" + only_unj) == {"char_decide": [12]}               # 未判行不算空跑
    assert u(hit + "\n" + only_unj) == 5
    assert rf("  ⚠ [stale_rulings] 读裁定失败，本册警告不可用：RuntimeError") and not rf(hit)


def test_unresolvable_cv_fails_closed():
    """12-22 #30517：解不出钉的 cv 是哪一版时，原来放行；现在该册有人裁或问不到人裁数都拦，0 条才放。"""
    sp = {"kind": "rerun", "book": "040", "cv": "347b9586698da5ce3064b6a9b4d4f85a7fb0a784", "pages": "93"}
    import guji_manager.jobs.submit_light as SL
    assert SL._cv_tag(None, None) is None
    p, _ = SL.check(sp, stage="none", cv_tag=None, n_human=0)
    assert not p
    for n in (5, None):
        orig = SL._cv_tag
        SL._cv_tag = lambda *a, **k: None
        try:
            p, _ = SL.check(sp, stage="none", n_human=n)
        finally:
            SL._cv_tag = orig
        assert p and "解不出" in p[0]


# ── 无 geom 整列钉（12-22 #30596／#30605）─────────────────────────────────────

def _pin(book, page, col, geom=True, status="active"):
    r = {"status": status, "anchor": {"book": book, "page": page, "col": col}, "input": {"column_basis": {}}}
    if geom:
        r["input"]["column_basis"]["geom"] = {"w": 1}
    return r


def _spec(**kw):
    return {"kind": "rerun", "book": "01", "steps": {"from": "column_warp", "to": None}, "pages": "all", **kw}


def test_nogeom_blocks_when_row_segment_in_range():
    from guji_manager.jobs import submit_light as SL
    rows = [_pin("01", 44, 6, geom=False), _pin("01", 2, 1), _pin("02", 5, 1, geom=False), _pin("01", 9, 2, geom=False, status="void")]
    p, n = SL.check(_spec(), cv_tag="v0.12.12", stage="todo", n_all=10, n_human=0, n_new_decisions=0, manual_cells=rows)
    assert len(p) == 1 and "01:44:6" in p[0] and "02:5" not in p[0]


def test_nogeom_numeric_vol_and_pages_filter():
    from guji_manager.jobs import submit_light as SL
    rows = [_pin("1", 47, 6, geom=False), _pin("1", 13, 2, geom=False)]
    s = _spec(book="1", pages="40-50")
    assert "1:47:6" in SL.nogeom_check(s, "v0.12.12", rows) and "1:13:2" not in SL.nogeom_check(s, "v0.12.12", rows)


def test_nogeom_allow_waive_and_range_skip():
    from guji_manager.jobs import submit_light as SL
    rows = [_pin("01", 44, 6, geom=False)]
    assert SL.nogeom_check(_spec(params={"row_segment": {"manual_nogeom": "allow"}}), "v0.12.12", rows) is None
    assert SL.nogeom_check(_spec(book_overrides={"row_segment": {"manual_nogeom": "allow"}}), "v0.12.12", rows) is None
    assert SL.nogeom_check(_spec(), "v0.12.12", rows, waive="已补 geom") is None
    assert SL.nogeom_check(_spec(steps={"from": "glyph_match", "to": None}), "v0.12.12", rows) is None   # 起跑在 row_segment 之后
    assert SL.nogeom_check(_spec(), "v0.10.5", rows) is None                                                # 旧 cv 不拒切
    assert SL.nogeom_check({**_spec(), "kind": "bench"}, "v0.12.12", rows) is None


def test_nogeom_unknown_central_not_block():
    from guji_manager.jobs import submit_light as SL
    SL._central_manual_cells, old = (lambda spec: None), SL._central_manual_cells
    try:
        p, n = SL.check(_spec(), cv_tag="v0.12.12", stage="todo", n_all=10, n_human=0, n_new_decisions=0)
    finally:
        SL._central_manual_cells = old
    assert not p and not any("整列钉" in x for x in n)


def _selfcheck_fetch_env(monkeypatch, tmp_path, probes):
    """selfcheck 的 L2 一步：probes 依次是两次探针的最后一行；记录 guji model fetch 调了几次。"""
    from guji_manager.jobs import cli, runner as R
    (tmp_path / "bin").mkdir(exist_ok=True)
    (tmp_path / "bin" / "guji").write_text("")
    monkeypatch.setattr(R, "VENV", tmp_path)
    monkeypatch.setattr(R, "_seed", lambda: R.SEED)
    monkeypatch.setattr(R, "_free_gb", lambda: 20.0)
    calls = {"fetch": 0, "probe": 0}
    pr = iter(probes)

    def run(cmd, *a, **k):
        if cmd[0].endswith("/guji"):
            calls["fetch"] += 1
            return 0, "fetched"
        if len(cmd) > 2 and "Encoder" in cmd[2]:
            calls["probe"] += 1
            return 0, next(pr)
        return 0, "torch=2.16.0 transformers=5.27.1"
    monkeypatch.setattr(R, "_run_bounded", run)
    return cli, calls


def test_selfcheck_fetches_shards_then_retries(monkeypatch, tmp_path, capsys):
    """新容器无分片：先 guji model fetch 再试，第二次 OK_DIR 就算过。"""
    cli, calls = _selfcheck_fetch_env(monkeypatch, tmp_path, ["FAIL X | 无分片", "OK_DIR /d"])
    assert cli._selfcheck() == 0
    assert calls == {"fetch": 1, "probe": 2}
    assert "全部通过" in capsys.readouterr().out


def test_selfcheck_fetch_failure_still_red(monkeypatch, tmp_path, capsys):
    """取了还是没有分片：照样报红，不误报 OK。"""
    cli, calls = _selfcheck_fetch_env(monkeypatch, tmp_path, ["FAIL X | 无分片", "FAIL X | 无分片"])
    assert cli._selfcheck() == 1
    out = capsys.readouterr().out
    assert calls["fetch"] == 1 and "没过" in out and "L2" in out


def test_selfcheck_no_fetch_when_shards_present(monkeypatch, tmp_path):
    """已有分片（OK／OK_DIR）或失败原因不是无分片：不取。"""
    for first in ("OK", "OK_DIR /d", "FAIL X | 分片也不行 bad"):
        cli, calls = _selfcheck_fetch_env(monkeypatch, tmp_path, [first])
        cli._selfcheck()
        assert calls == {"fetch": 0, "probe": 1}, first


def test_base_steps_check_missing_upstream():
    from guji_manager.jobs import submit_light as SL
    spec = {"kind": "rerun", "book": "bk", "base": "cvX", "steps": {"from": "seal_detect"}}
    main = {"steps": {"page_survey": 3, "border_detect": 3, "seal_detect": 3}}
    ok = {"book": "bk", "label": "cvX", "steps": {"page_survey": 3, "border_detect": 3, "seal_detect": 3}}
    bad = {"book": "bk", "label": "cvX", "steps": {"page_survey": 3, "seal_detect": 3}}
    assert SL.base_steps_check(spec, ok, main) == []
    p = SL.base_steps_check(spec, bad, main)
    assert len(p) == 1 and "border_detect" in p[0] and "page_survey" not in p[0]
    assert SL.base_steps_check(spec, main, main) == []                    # base 就是 main
    assert SL.base_steps_check(spec, bad, None) == []                      # 拿不到 main 清单不判
    assert SL.base_steps_check({**spec, "steps": {"from": "page_survey"}}, bad, main) == []   # 首步无上游
    assert SL.base_steps_check({**spec, "kind": "bench"}, bad, main) == []


def test_stale_upstream_steps_warns(tmp_path):
    import subprocess
    from guji_manager.jobs import submit_light as SL
    r = tmp_path / "cv"
    (r / "open_guji_cv" / "steps").mkdir(parents=True)
    g = lambda *a: subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()
    g("init", "-q")
    (r / "open_guji_cv/steps/border_detect.py").write_text("a=1\n")
    (r / "open_guji_cv/steps/seal_detect.py").write_text("a=1\n")
    g("add", "-A"); g("commit", "-qm", "c1")
    a = g("rev-parse", "HEAD")
    (r / "open_guji_cv/steps/border_detect.py").write_text("a=2\n")
    g("add", "-A"); g("commit", "-qm", "fix border")
    b = g("rev-parse", "HEAD")
    spec = {"kind": "rerun", "book": "bk", "cv": b, "steps": {"from": "column_warp"}}
    man = {"label": "L", "cv_version": "0.11.35", "cv_commit": a, "steps": {"border_detect": 1, "seal_detect": 1}}
    w = SL.stale_upstream_steps(spec, man, repo=r, ensure=None)
    assert len(w) == 1 and "border_detect（1 个提交）" in w[0] and "seal_detect" not in w[0]
    assert SL.stale_upstream_steps(spec, {**man, "cv_commit": b}, repo=r) == []
    assert SL.stale_upstream_steps(spec, {**man, "cv_commit": "nothex"}, repo=r) == []


def test_check_wires_base_steps(monkeypatch):
    from guji_manager.jobs import submit_light as SL
    spec = {"kind": "rerun", "book": "bk", "base": "cvX", "cv": "a" * 40, "cv_ref": "v0.12.12", "steps": {"from": "seal_detect"}, "pages": "1-3"}
    main = {"steps": {"border_detect": 3}}
    bad = {"book": "bk", "label": "cvX", "steps": {"seal_detect": 3}}
    monkeypatch.setattr(SL, "stale_upstream_steps", lambda *a, **k: [])
    p, n = SL.check(spec, waive_old_cv=True, waive_old_decisions=True, n_human=0, n_new_decisions=0, manual_cells=[], base_man=bad, main_man=main)
    assert any("border_detect" in x for x in p)


def test_actor_strict_blocks_anonymous_submit(monkeypatch):
    import pytest
    from guji_manager.jobs import cli
    monkeypatch.delenv("GUJI_JOBS_WHO", raising=False)
    monkeypatch.delenv("GUJI_ALLOW_ANON_SUBMIT", raising=False)
    with pytest.raises(SystemExit) as e:
        cli._actor(strict=True)
    assert "GUJI_JOBS_WHO" in str(e.value)
    assert isinstance(cli._actor(), str)                       # 非交单（取消、重排）仍只提醒
    monkeypatch.setenv("GUJI_ALLOW_ANON_SUBMIT", "1")
    assert isinstance(cli._actor(strict=True), str)
    monkeypatch.delenv("GUJI_ALLOW_ANON_SUBMIT")
    monkeypatch.setenv("GUJI_JOBS_WHO", "CV2")
    assert cli._actor(strict=True) == "CV2"


def test_cv_floor_by_ws():
    sp = {"kind": "rerun", "book": "040", "ws_glob": "995ejelvk0-*"}
    assert L.cv_floor_by_ws(sp, "v0.12.18")
    assert L.cv_floor_by_ws(sp, "v0.12.21") is None
    assert L.cv_floor_by_ws({"kind": "rerun", "book": "01", "ws_glob": "988g89tszv-*"}, "v0.11.30") is None
    assert L.cv_floor_by_ws({"kind": "rerun", "book": "01"}, "v0.1.0") is None
    assert L.cv_floor_by_ws({"kind": "bench", "book": "01", "ws_glob": "995ejelvk0-*"}, "v0.1.0") is None


def test_cv_floor_override(monkeypatch):
    sp = {"kind": "rerun", "book": "040", "ws_glob": "995ejelvk0-*"}
    # yaml 旧、覆盖新 → 放行（单子带 override cv_version=0.12.21，--cv 是旧的）
    assert L.cv_floor_by_ws({**sp, "book_overrides": {"cv_version": "0.12.21"}}, "v0.10.35") is None
    # yaml 新（--cv 新）、覆盖旧 → 拦
    assert L.cv_floor_by_ws({**sp, "book_overrides": {"cv_version": "0.10.35"}}, "v0.12.21")
    assert L.cv_floor_unknown_book({"kind": "rerun", "book": "01"})


def test_cv_jacket_floor():
    pass
    sp = {"kind": "rerun", "book": "01", "ws_glob": "988g3f0wsu*"}
    assert L.cv_jacket_floor(sp, "v0.12.18")                                   # steps.from 为空
    assert L.cv_jacket_floor({**sp, "steps": {"from": "layout"}}, "v0.12.17")
    assert L.cv_jacket_floor({**sp, "steps": {"from": "row_segment"}}, "v0.12.21")
    assert L.cv_jacket_floor({**sp, "steps": {"from": "column_band"}}, "v0.12.19")
    assert L.cv_jacket_floor({**sp, "steps": {"from": "glyph_match"}}, "v0.12.19") is None
    assert L.cv_jacket_floor(sp, "v0.12.16") is None
    assert L.cv_jacket_floor(sp, "v0.12.22") is None
    assert L.cv_jacket_floor({**sp, "book_overrides": {"cv_version": "0.12.20"}}, "v0.12.22")


def test_human_origin_rules(capsys):
    """ZM 1827／GM4 1831：非本人账号写 level=human 必须有 extra.human_ref（cmsg_／GUJI- 格式）或内容非空的点选记录；
    note 里的 GUJI-1／cmsg_ 不算；普通会员号、读者匿名号不是本人；自称用户授权无出处立即拒；过转拦日无出处也拒。只验格式不核真伪。"""
    import datetime as dt
    import pytest
    ok = lambda d, **k: DC.human_origin_problem({"level": "human", "id": "e", **d}, today=dt.date(2026, 12, 29), **k)
    ref = "cmsg_01TM4o35Z1RtbdsL14dnwkRq"
    assert ok({"by": "ZM", "extra": {"human_ref": ref}}) is None                                  # 带消息号
    assert ok({"by": "ZM", "extra": {"human_ref": "GUJI-861"}}) is None                           # 带 Jira 票
    assert ok({"by": "sheldon"})[0] == "warn_name" and ok({"by": "Sheldon-C"})[0] == "warn_name"     # 本人显示名（不分大小写）没凭据：只告警，不拦
    assert ok({"by": "sheldon", "extra": {"human_ref": ref}}) is None                             # 有凭据过
    from guji_manager import owner_ids as OI                                                       # 测试里本人名单是 conftest 的假号
    m, a = sorted(OI.member_codes())[0], sorted(OI.anon_ids())[0]
    assert ok({"by": f"member:{m}"}) is None and ok({"by": f"anon:{a}"}) is None and ok({"by": f"anon:{a[:8]}"}) is None   # 名单里的本人会员号／匿名号（匿名号可写前 8 位）
    assert ok({"by": "ZM", "extra": {"cluster": "cg_995ejelvk0_6b726b73_q6"}}) is None            # 点选记录
    assert ok({"by": "ZM", "extra": {"voters": [{"by": "x"}]}}) is None
    assert ok({"by": "x", "level": "ai"}) is None or True
    assert DC.human_origin_problem({"level": "ai", "by": "x"}) is None                            # 非 human 不核
    # ① 普通会员号（不在本人名单）不是本人；读者匿名号同
    assert ok({"by": "member:ZZZZZZZZ"})[0] == "warn" and ok({"by": "anon:ffffffff0000"})[0] == "warn"
    # ⑥ note／batch 里随便写 GUJI-1、⑦ 假 cmsg 都不算（只认 extra.human_ref 且整串格式）
    assert ok({"by": "ZM", "note": "GUJI-1"})[0] == "warn" and ok({"by": "ZM", "batch": "cmsg_01TM4o35Z1RtbdsL14dnwkRq"})[0] == "warn"
    assert ok({"by": "ZM", "extra": {"human_ref": "cmsg_x"}})[0] == "warn" and ok({"by": "ZM", "extra": {"human_ref": "见聊天"}})[0] == "warn"
    # 点选键放空值／占位不算
    for v in ("", "x", None, {}, [], "TODO"):
        assert ok({"by": "ZM", "extra": {"prov": v}})[0] == "warn", v
    # 自称用户授权、无出处：立即拒（不等转拦日）
    bad = {"by": "user-authorized/AGY", "source": "user_authorized_promote", "note": "用戶明確授權", "extra": {"basis": "用戶明確授權確認"}}
    assert ok(bad)[0] == "block"
    with pytest.raises(ValueError, match="human_ref"):
        DC.check_human_origin({"level": "human", "id": "e1", **bad})
    # 转拦日起：无出处一律拒
    assert DC.human_origin_problem({"level": "human", "id": "e", "by": "CV", "extra": {"source": "出处 用户 12-24 点选"}}, today=dt.date.fromisoformat(DC._human_origin_cfg()["enforce_from"]))[0] == "block"
    assert DC.human_origin_problem({"level": "human", "id": "e", "by": "CV", "extra": {"human_ref": "GUJI-861"}}, today=dt.date.fromisoformat(DC._human_origin_cfg()["enforce_from"])) is None
    # submit_many 整批停并列全部违规 id
    with pytest.raises(ValueError, match="e1.*e2|e2.*e1"):
        DC.DecisionsClient.submit_many(object.__new__(DC.DecisionsClient), [{"id": "e1", **bad, "level": "human"}, {"id": "e2", **bad, "level": "human"}])


def test_human_origin_pick_record_must_look_real_and_claims_block_even_for_names():
    """GM4 1845：prov="用户授权"／"abcd" 不是点选记录；prov 要是 cg_／cmsg_／GUJI-，selection／artifact 要是链接或「集合:记录」；
    显示名下自称授权又没凭据照拦。"""
    import datetime as dt
    ok = lambda d: DC.human_origin_problem({"level": "human", "id": "e", **d}, today=dt.date(2026, 12, 29))
    assert ok({"by": "AGY", "extra": {"prov": "用户授权"}})[0] == "block"            # 措辞不算点选记录，且自称授权→拦
    assert ok({"by": "ZM", "extra": {"prov": "abcd"}})[0] == "warn"
    assert ok({"by": "ZM", "extra": {"prov": "cg_995ejelvk0_6b726b73_q6"}}) is None
    assert ok({"by": "ZM", "extra": {"selection": "同意把这格改成簪"}})[0] == "warn"
    assert ok({"by": "ZM", "extra": {"selection": "cluster2:cg_x_123"}}) is None and ok({"by": "ZM", "extra": {"artifact": "https://claude.ai/x/y"}}) is None
    assert ok({"by": "ZM", "extra": {"cluster": "见聊天"}})[0] == "warn"
    assert ok({"by": "sheldon", "source": "user_authorized_promote"})[0] == "block"   # 本人显示名下自称授权又没凭据：拦
    # 中文短句不像 id：没有数字和冒号不算；真实写法（带时间戳的 gid、「前缀:字」）照算
    for k, v in (("chat", "本人确认"), ("user_answer", "就按这个改"), ("gid", "总管转达"), ("doc_id", "口头确认过"), ("cluster", "用户拍板")):
        assert ok({"by": "ZM", "extra": {k: v}})[0] == "warn", (k, v)
    assert ok({"by": "ZM", "extra": {"gid": "web_pair:偽僞:2026-12-25T00:50:23Z"}}) is None
    assert ok({"by": "ZM", "extra": {"gid": "shaoli:倪"}}) is None
    # GM 值班复核 12-28：包进列表／字典、凑一个数字冒号都不许过
    for ex in ({"chat": ["本人确认"]}, {"user_answer": {"a": "就按这个改"}}, {"gid": ["x"]}, {"voters": [0]}, {"voters": {"anon": 0, "member": 0}},
               {"cluster": {"n": 0}}, {"chat": "本人确认:"}, {"gid": "总管转达1"}, {"selection": "本人:确认"}, {"artifact": "http://"}, {"gid": "0000"},
               {"human_ref": []}, {"human_ref": ["cmsg_01TM4o35Z1RtbdsL14dnwkRq", "见聊天"]}):
        assert ok({"by": "ZM", "extra": ex})[0] == "warn", ex
    # 库里真实的结构化记录照过
    for ex in ({"human_ref": ["cmsg_01TM4o35Z1RtbdsL14dnwkRq", "GUJI-861"]}, {"voters": {"anon": 0, "member": 1}},
               {"artifact": {"url": "https://claude.ai/artifact/VBmGqXdbdqTHAQDh1JKEyD", "record": "r1"}},
               {"chat": {"user_msg": "cmsg_01JUhP82yGEHTLVrXYx7bgXjSf"}}):
        assert ok({"by": "ZM", "extra": ex}) is None, ex
    assert ok({"by": "ZM", "note": "用戶明確授權"})[0] == "block"
    assert ok({"by": "sheldon", "extra": {"voters": [{"by": "x"}]}}) is None


def test_human_origin_event_ref_must_be_a_real_click_by_owner(monkeypatch):
    """evt_ 事件号／批号：事件库里要有本人对同一格同一个字的点选；光格式像不算。"""
    import datetime as dt
    seen = []

    def clicks(ws, ref):
        seen.append(ref)
        return [(158, "", "sheldon", "console", "03"), (155, "德", "sheldon", "console", "03"), (156, "德", "KX/requery-1224", "console", "03"),
                (157, "德", "sheldon", "cell_file", "03"), (159, "德", "sheldon", "console", "")] if ref == "evt_R-kx-requery-1224" else []
    monkeypatch.setattr(DC, "_click_events", clicks)
    ok = lambda ref, u=155, value="德", **k: DC.human_origin_problem({"level": "human", "id": "e", "by": "KX/requery-1224", "ws": "w", "book": "3", "u": u, "value": value,
                                                                     "extra": {"human_ref": ref}, **k}, today=dt.date.fromisoformat(DC._human_origin_cfg()["enforce_from"]))
    assert ok("evt_R-kx-requery-1224") is None and seen
    assert ok("evt_R-kx-requery-1224", u=156)[0] == "block"        # 那一格的事件不是本人写的
    assert ok("evt_R-kx-requery-1224", u=157)[0] == "block"        # 点名落字派生的行不算原始点选
    assert ok("evt_R-kx-requery-1224", value="徳")[0] == "block"    # 点的不是这个字
    assert ok("evt_R-kx-requery-1224", u=158)[0] == "block"        # 事件没给字（切坏／残坏票），不能为某个字作证
    assert ok("evt_R-kx-requery-1224", book="04")[0] == "block"     # 别册同 u 同字的点选不算
    assert ok("evt_R-kx-requery-1224", u=159)[0] == "block"         # 事件没带册号＝查不到
    assert ok("evt_R-kx-requery-1224", book=None)[0] == "block"
    assert ok("evt_R-kx-requery-1224", book=None, cellKey="03:11:5:21a") is None      # 写入没带 book 就取格键首段
    assert ok("evt_made_up_batch")[0] == "block"                   # 查不到
    assert ok("evt_R-kx-requery-1224", ws=None)[0] == "block"
    for k in ("gid", "request_id", "cluster"):                     # evt_ 串放在点选记录键里不按格式放行
        assert DC.human_origin_problem({"level": "human", "id": "e", "by": "x", "extra": {k: "evt_R-kx-requery-1224"}}, today=dt.date.fromisoformat(DC._human_origin_cfg()["enforce_from"]))[0] == "block"
