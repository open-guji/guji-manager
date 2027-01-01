import pytest
"""退役参数键：交单预检拒交（表按单子钉的 cv 提交读）＋执行机把 RetiredParamError 记 blocked（#32022）。"""
import json

from guji_manager.jobs import retired_check as RC
from guji_manager.jobs import runner as R
from guji_manager.jobs.submit_gate import GateResult

SRC = b'''
from dataclasses import dataclass
@dataclass(frozen=True)
class Retired:
    value: object
    in_dump: str
    step_version: str
    since: str
    why: str
RETIRED = {"cell_shrink.manual_fit_clamp": Retired(False, "never", "1.26", "0.12.46", "x"),
           "row_segment.manual_follow_window": Retired(False, "never", "1.0", "0.12.46", "x")}
'''
TABLE = {"cell_shrink.manual_fit_clamp": (False, "0.12.46"), "row_segment.manual_follow_window": (False, "0.12.46")}


def test_load_table():
    assert RC.load_table(SRC) == TABLE
    assert RC.load_table(None) == {}            # 那版 cv 没有这套机制
    assert RC.load_table(b"def (") is None                  # 语法树、exec 都读不了：只告警


def test_scan_params_only_non_registered_values():
    p = {"cell_shrink": {"manual_fit_clamp": True, "other": 1}, "row_segment": {"manual_follow_window": False}}
    hits = RC.scan_params(p, TABLE, "册 yaml 的 params")
    assert [h["key"] for h in hits] == ["cell_shrink.manual_fit_clamp"]      # 写登记值的 cv 静默丢，不拦


def test_check_layers_overrides_and_switches():
    layers = [("册 yaml", {"params": {"row_segment": {"manual_follow_window": True}}, "page_switches": "ps.jsonl"})]
    sw = "\n".join(json.dumps(x) for x in [
        {"book": "2", "step": "cell_shrink", "pages": [1], "set": {"manual_fit_clamp": True}},
        {"book": "9", "step": "cell_shrink", "pages": [1], "set": {"manual_fit_clamp": True}},   # 别的册
        {"book": "2", "step": "cell_shrink", "pages": [2], "set": {"other": 1}}])
    res = GateResult()
    hits = RC.check(res, table=TABLE, vol="2", ref="v0.12.47", layers=layers, ov={},
                    extra=[("单子 override", {"params": {"cell_shrink": {"manual_fit_clamp": True}}})],
                    ws="w", gws=None, fetch=lambda w, rel: sw)
    assert len(hits) == 3 and len(res.problems) == 3
    assert any("ps.jsonl 第 1 行" in p and "删掉这一行" in p for p in res.problems)


def test_unreadable_table_or_switches_only_warn():
    res = GateResult()
    RC.check(res, table=None, vol="2", ref="v1", layers=[], ov={}, extra=[], ws="w", gws=None)
    assert not res.problems and res.warnings
    res = GateResult()
    RC.check(res, table=TABLE, vol="2", ref="v1", layers=[("册 yaml", {"page_switches": "a.jsonl"})], ov={},
             extra=[], ws="w", gws=None, fetch=lambda w, rel: None)
    assert not res.problems and "取不到" in res.warnings[0]


def test_runner_recognizes_retired_error():
    msg = ("准备「取原图」段失败：bash rerun_prep.sh 2 退出码 1：open_guji_cv.core.retired_params.RetiredParamError: "
           "maijing_page_switches.jsonl 第 1 行：cell_shrink.manual_fit_clamp 从 cv 0.12.46 起已退役，行为固定为 False（开关清理）")
    assert R._CONFIG_ERR.search(msg)                   # 不再算环境失败
    m = R._RETIRED_ERR.search(msg)
    assert m["key"] == "cell_shrink.manual_fit_clamp" and m["where"] == "maijing_page_switches.jsonl 第 1 行" \
        and m["since"] == "0.12.46" and m["fixed"] == "False"
    # 机器上 cv 装错版本也会报 ValidationError，不能一律当配置错（协调者 12-27）
    assert not R._CONFIG_ERR.search("pydantic_core._pydantic_core.ValidationError: 1 validation error")


def test_load_table_ast_without_exec_and_fallback():
    import sys
    before = set(sys.modules)
    assert RC.load_table(SRC) == TABLE                    # 先走语法树，不执行代码
    assert "_guji_retired_params_probe" not in set(sys.modules) - before
    odd = SRC + b'\nRETIRED.update({f"a.{k}": Retired(1, "never", "1", "0.1", "x") for k in "ab"})\n'
    assert RC.load_table(odd) == {**TABLE, "a.a": (1, "0.1"), "a.b": (1, "0.1")}   # 推导式：语法树读不了，退回 exec
    assert RC._table_from_ast(SRC.decode()) == TABLE


def test_why_picks_exception_line_not_summary():
    lines = ["Traceback (most recent call last):", '  File "a.py", line 1, in f', "    boom()",
             "open_guji_cv.core.corpus_pin.CorpusDrift: 语料库 v7 的清单与当前文件不符（改了 2）；先 guji corpus pin",
             "✗ glyph_match 返回码 1，后面的步不跑了", "  ⓘ 本册产物还没存进产物包"]
    w = R._why(lines, 1)
    assert w.startswith("open_guji_cv.core.corpus_pin.CorpusDrift: 语料库 v7") and "glyph_match 返回码 1" in w
    assert R._why(["✗ x 返回码 1"], 1) == "✗ x 返回码 1"           # 没有 traceback：照旧


def _bare_job(monkeypatch):
    j = R.Job.__new__(R.Job)
    j.dry, j.stage, j.events = False, "prep", []
    j.ev = lambda m, level="info", **k: j.events.append((level, m))
    return j


def test_pin_gate_blocks_on_drift_and_only_warns_when_unreadable(monkeypatch):
    from guji_manager.jobs import submit_gate as SG
    j = _bare_job(monkeypatch)
    bad = GateResult(problems=["5：语料总号 7（底库 b43）对不上目标 cv"])
    monkeypatch.setattr(SG, "check", lambda sp, probe=True, only_pins=False, **k: bad)
    import pytest
    with pytest.raises(R.StageError) as e:
        j._pin_gate({"book": "5"})
    assert e.value.outcome == "blocked" and "b43" in str(e.value) and "不会自动重排" in str(e.value)
    monkeypatch.setattr(SG, "check", lambda *a, **k: (_ for _ in ()).throw(OSError("连不上中心库")))
    j._pin_gate({"book": "5"})                                 # 核不成：只告警，照旧往下
    assert j.events and j.events[-1][0] == "warn"
    monkeypatch.setenv("GUJI_PREP_PIN_GATE", "0")              # 开关已删：设了报错
    with pytest.raises(SystemExit, match="GUJI_PREP_PIN_GATE"):
        j._pin_gate({"book": "5"})


def test_pin_gate_fetches_book_repo_first_for_git_mode(monkeypatch, tmp_path):
    """git 模式的书钉子账、清单在书仓里：准备段核钉前先取书仓，把路径交给预检（执行机上不再误拦，2027-01-01）；取不到只告警。"""
    from guji_manager.jobs import submit_gate as SG
    j = _bare_job(monkeypatch)
    seen = {}
    monkeypatch.setattr(SG, "check", lambda sp, probe=True, only_pins=False, ws_dir=None: seen.setdefault("d", ws_dir) and GateResult())
    monkeypatch.setattr(R, "resolve_ws_repo", lambda sp: "guji-workspace/x")
    monkeypatch.setattr(R.BR, "ensure", lambda repo: (tmp_path, "cloned"))
    j._pin_gate({"book": "5"})
    assert seen["d"] == tmp_path
    seen.clear()
    monkeypatch.setattr(R.BR, "ensure", lambda repo: (_ for _ in ()).throw(OSError("no cred")))
    monkeypatch.setattr(SG, "check", lambda sp, probe=True, only_pins=False, ws_dir=None: seen.setdefault("d", "none") and GateResult())
    j._pin_gate({"book": "5"})
    assert seen["d"] == "none" and any(l == "warn" and "取书仓失败" in m for l, m in j.events)


def test_cv_head_ok_only_when_seed_matches(tmp_path, monkeypatch):
    import subprocess
    repo = tmp_path / "seed"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    g("init", "-q"); g("config", "user.email", "a@b"); g("config", "user.name", "x")
    (repo / "f").write_text("1"); g("add", "f"); g("commit", "-qm", "one"); one = g("rev-parse", "HEAD")
    (repo / "f").write_text("2"); g("commit", "-qam", "two")
    monkeypatch.setattr(R, "SEED", repo)
    monkeypatch.setattr(R, "_seed", lambda: repo)
    j = _bare_job(monkeypatch)
    j.dry, j.spec = False, {"cv": one}
    assert not j._cv_head_ok()                  # 种子仓被快进到 two：不能跳过准备
    assert any("不跳过准备" in m for _lv, m in j.events)
    g("checkout", "-q", one)
    assert j._cv_head_ok()                      # 对上了：可以跳
    monkeypatch.setattr(R, "SEED", tmp_path / "none")
    monkeypatch.setattr(R, "_seed", lambda: tmp_path / "none")
    assert not j._cv_head_ok()                  # 读不出 HEAD：当作不一致


def test_update_self_skips_while_a_job_runs(tmp_path, monkeypatch, capsys):
    import os
    from guji_manager.jobs import cli as C
    monkeypatch.setattr(R, "HOME", tmp_path)
    (tmp_path / "run-one-42.pid").write_text(str(os.getpid()))      # 本进程当「还在跑的 run-one」
    monkeypatch.setattr(C, "_is_run_one", lambda pid, jid, f=None: C._alive(pid))
    assert C._busy_run_ones() == [42]
    monkeypatch.setattr(R, "_runner_outdated", lambda: True)
    monkeypatch.setattr(R, "_manager_outdated", lambda: True)
    monkeypatch.setattr(R, "_refresh_runner", lambda: (_ for _ in ()).throw(AssertionError("不该更新")))
    assert C._update_self() == 0
    assert "#42" in capsys.readouterr().out
    (tmp_path / "run-one-42.pid").write_text("999999")               # 进程已不在：照常更新
    assert C._busy_run_ones() == []


def test_busy_run_ones_clears_stale_pid(tmp_path, monkeypatch, capsys):
    """pid 文件指向的进程不是 run-one（pid 被复用）或已不在：不算在跑，清掉残留（cc-B-33 #30678 拦住更新）。"""
    import os
    from guji_manager.jobs import cli as C, runner as R
    monkeypatch.setattr(R, "HOME", tmp_path)
    (tmp_path / "run-one-30678.pid").write_text(str(os.getpid()))      # 活着，但是 pytest，不是 run-one
    (tmp_path / "run-one-30679.pid").write_text("999999")             # 不存在
    assert C._busy_run_ones() == []
    assert not list(tmp_path.glob("run-one-*.pid")) and "清掉残留" in capsys.readouterr().out
    monkeypatch.setattr(C, "_alive", lambda pid: True)
    monkeypatch.setattr(C.Path, "read_bytes", lambda self: b"python\x00-m\x00guji_manager.jobs\x00run-one\x00777\x00")
    assert C._is_run_one(123, 777) and not C._is_run_one(123, 778)


def test_pid_started_after_pidfile_is_stale(tmp_path, monkeypatch):
    """pid 文件写好之后才起的同号进程（开机后 pid 被复用）不是那个 run-one。"""
    import os
    from guji_manager.jobs import cli as C
    f = tmp_path / "run-one-5.pid"
    f.write_text("123")
    monkeypatch.setattr(C, "_alive", lambda pid: True)
    monkeypatch.setattr(C.Path, "read_bytes", lambda self: b"python\x00run-one\x005\x00")
    t = f.stat().st_mtime
    monkeypatch.setattr(C, "_proc_start_ts", lambda pid: t - 100)
    assert C._is_run_one(123, 5, f)
    monkeypatch.setattr(C, "_proc_start_ts", lambda pid: t + 3600)
    assert not C._is_run_one(123, 5, f)


@pytest.mark.parametrize("old, new", [(9, 10), (7, 8)])     # 册 6：v9→10（#32054）；册 4：v7→8（#32052）
def test_local_cfg_diff_catches_stale_corpus_like_32054(tmp_path, monkeypatch, old, new):
    """#32054（脉经册 6）：中心库 corpus 10，本机旧 yaml corpus 9，其余相同。cv_version 跟单所以不算；corpus 没被 --corpus 覆盖就必须拦。"""
    from guji_manager.jobs import runner as R
    from guji_manager.datastore import packs
    data = tmp_path / "99k3i35yww"
    (data / "books").mkdir(parents=True)
    f = data / "books" / "6.yaml"
    body = ('id: "6"\ntitle: "脈經 第6冊"\n{cv}\n{corpus}\nraw_dir: data_full/06\nparams:\n  border_detect:\n    vline_track: false\n')
    center = body.format(cv='cv_version: "0.12.47"', corpus=f"corpus: {new}   # 12-27 底库 b51")
    f.write_text(body.format(cv='cv_version: "0.12.48"', corpus=f"corpus: {old}   # 12-25 旧底库"), encoding="utf-8")

    class C:
        def rows(self, tbl, ws, cols=None, **kw):
            if tbl == "source_files":
                return iter([{"src_path": "books/6.yaml", "sha256": "x"}])
            return iter([{"src_path": "books/6.yaml", "raw": center}])
    monkeypatch.setattr(packs, "_client", lambda: C())
    job = R.Job.__new__(R.Job)
    job.dry = False
    job.ev = lambda m, **k: None
    job._cv_roots = lambda: ("p", str(data / "feedback"))
    assert job._local_cfg_diff({"book": "6"}) == ["books/6.yaml"]                      # 旧 corpus：拦
    assert job._local_cfg_diff({"book": "6", "book_overrides": {"corpus": new}}) == []  # 单上覆盖 corpus：这行不算
    f.write_text(body.format(cv='cv_version: "0.12.48"', corpus=f"corpus: {new}   # 12-27 底库 b51"), encoding="utf-8")
    assert job._local_cfg_diff({"book": "6"}) == []        # 只有 cv_version 不同（准备脚本改的）：不算


def test_bench_cache_low_disk_cleanup(tmp_path, monkeypatch):
    """单子收尾（不看盘余）：清 bench-cache 到上限内 下能重取的资源（work/ 不动）；别的单在跑、24 小时内有失败单则不清。"""
    import os, time
    from guji_manager.jobs import runner as R
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    root = tmp_path / "bench-cache"
    (root / "datahome").mkdir(parents=True)
    (root / "datahome" / "x.bin").write_bytes(b"1" * 2048)
    (root / "work" / "b1").mkdir(parents=True)
    (root / "work" / "b1" / "keep").write_text("k")
    (root / "pack.tgz").write_bytes(b"2" * 1024)
    msgs: list[str] = []
    monkeypatch.setattr(R, "_free_gb", lambda: 20.0)
    monkeypatch.setattr(R, "BENCH_CACHE_KEEP_GB", 0.0)       # 上限 0：全清；盘余多也清（收尾不看盘）
    assert R._clean_bench_cache_low(msgs.append, 1, busy=[7]) == 0 and (root / "datahome").exists()  # 别的单在跑
    R._bench_cache_mark_failed()
    assert R._clean_bench_cache_low(msgs.append, 1, busy=[]) == 0 and (root / "datahome").exists()   # 刚有单失败
    old = time.time() - 25 * 3600
    os.utime(root / R._BENCH_FAILED_MARK, (old, old))
    freed = R._clean_bench_cache_low(msgs.append, 1, busy=[])
    assert freed >= 3072
    assert not (root / "datahome").exists() and not (root / "pack.tgz").exists()
    assert (root / "work" / "b1" / "keep").exists()                          # bench 的中间目录不动
    assert any("释放" in m for m in msgs)


def test_self_claim_target_version():
    """自领机目标版本名单：单机条目优先于 default；读不到、格式坏、没有值一律返回 None（跟最新 tag）。"""
    from guji_manager.jobs import runner as R
    assert R._target_version("cc-C-5", None)[0] is None
    assert R._target_version("cc-C-5", "{坏")[0] is None
    assert R._target_version("cc-C-5", "[1]")[0] is None
    assert R._target_version("cc-C-5", '{"default": null}') == (None, "")
    assert R._target_version("cc-C-5", '{"default": "0.8.197"}')[0] == (0, 8, 197)
    assert R._target_version("cc-C-5", '{"default": "0.8.197", "cc-C-5": "0.8.198"}')[0] == (0, 8, 198)
    assert R._target_version("cc-C-6", '{"default": "0.8.197", "cc-C-5": "0.8.198"}')[0] == (0, 8, 197)
    assert R._target_version("cc-C-5", '{"default": "最新"}')[0] is None


def test_fetch_release_picks_smaller_of_latest_and_target(monkeypatch):
    """最新 tag 与目标版本取较小者；目标比所有 tag 都旧回退最新。"""
    import subprocess
    from guji_manager.jobs import runner as R
    tags = "\n".join(f"abc\trefs/tags/v0.8.{n}" for n in (195, 196, 197, 198))
    target = {"text": '{"default": "0.8.196"}'}
    fetched: list[str] = []

    def fake_run(cmd, **kw):
        c = " ".join(cmd)
        if "ls-remote" in c:
            return subprocess.CompletedProcess(cmd, 0, tags, "")
        if " show " in c:
            return subprocess.CompletedProcess(cmd, 0, target["text"], "")
        if " fetch " in c:
            fetched.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(R.subprocess, "run", fake_run)
    monkeypatch.setattr(R.S, "who", lambda: "cc-C-5")
    monkeypatch.setattr(R, "_checkout_version", lambda: None)
    R._fetch_release({})
    assert fetched[-1] == "refs/tags/v0.8.196"
    target["text"] = '{"default": "0.8.196", "cc-C-5": "0.8.198"}'
    R._fetch_release({})
    assert fetched[-1] == "refs/tags/v0.8.198"
    target["text"] = '{"default": "0.7.1"}'
    R._fetch_release({})
    assert fetched[-1] == "refs/tags/v0.8.198"
    target["text"] = ""
    R._fetch_release({})
    assert fetched[-1] == "refs/tags/v0.8.198"


def test_env_force_full_pull_flag():
    """本机配置核对不过后重做准备那一次，子进程环境带 GUJI_DB_FORCE_FULL=1（增量拉库看不见 ws 为空的变更，--force 也只是增量）；平时不带。"""
    from guji_manager.jobs import runner as R
    j = R.Job.__new__(R.Job)
    j.ws = None
    j.prep_override = None
    j.spec = {"book": "6", "kind": "rerun"}
    j.id = 1
    assert "GUJI_DB_FORCE_FULL" not in R.Job.env(j)
    j._force_full_pull = True
    assert R.Job.env(j)["GUJI_DB_FORCE_FULL"] == "1"


def test_bench_cache_keeps_recent_within_cap(tmp_path, monkeypatch):
    """收尾清到 BENCH_CACHE_KEEP_GB 以内：最近用过的留下，旧的清掉；日志写清释放和留下多少。"""
    import os, time
    from guji_manager.jobs import runner as R
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(R, "_free_gb", lambda: 40.0)
    monkeypatch.setattr(R, "BENCH_CACHE_KEEP_GB", 3000 / 2**30)
    root = tmp_path / "bench-cache"
    root.mkdir()
    for name, age in (("new.bin", 10), ("mid.bin", 100), ("old.bin", 1000)):
        f = root / name
        f.write_bytes(b"x" * 2000)
        t = time.time() - age
        os.utime(f, (t, t))
    msgs: list[str] = []
    freed = R._clean_bench_cache_low(msgs.append, 1, busy=[])
    assert freed == 4000 and (root / "new.bin").exists()
    assert not (root / "mid.bin").exists() and not (root / "old.bin").exists()
    assert any("释放" in m and "留" in m for m in msgs)


def test_release_pick_keeps_local_version_when_list_unusable():
    """名单读不到／格式坏／没有 default 键：保持本机版本，不跟最新 tag；本机版本读不出来才跟最新；default 空＝明确放开。"""
    from guji_manager.jobs import release_pick as RP
    tags = RP.parse_tags(f"abc\trefs/tags/v0.8.{n}" for n in (200, 201, 202, 203))
    for bad in (None, "", "{坏", "[1]", '{"cc-C-9": "0.8.203"}', '{"default": "最新"}'):
        assert RP.pick(tags, "cc-C-5", bad, (0, 8, 202))[0] == "v0.8.202", bad
        assert RP.pick(tags, "cc-C-5", bad, None)[0] == "v0.8.203", bad
    assert RP.pick(tags, "cc-C-5", '{"default": null}', (0, 8, 200))[0] == "v0.8.203"
    assert RP.pick(tags, "cc-C-5", '{"default": ""}', (0, 8, 200))[0] == "v0.8.203"
    ok = '{"default": "0.8.202", "cc-C-17": "0.8.203"}'
    assert RP.pick(tags, "cc-C-5", ok, (0, 8, 200))[0] == "v0.8.202"
    assert RP.pick(tags, "cc-C-17", ok, (0, 8, 200))[0] == "v0.8.203"
    # 本机低于最低版本才升到最低版本；名单读不到时也一样
    assert RP.pick(tags, "cc-C-5", None, (0, 8, 199), (0, 8, 201))[0] == "v0.8.201"
    assert RP.pick(tags, "cc-C-5", None, (0, 8, 202), (0, 8, 201))[0] == "v0.8.202"
    assert RP.pick(tags, "cc-C-5", ok, (0, 8, 199), (0, 8, 202))[0] == "v0.8.202"
    note = RP.pick(tags, "cc-C-5", None, (0, 8, 199), (0, 8, 201))[1]
    assert "低于最低版本" in note and "保持本机" in note


def test_release_pick_cli(tmp_path):
    """准备段（ensure_manager.sh）用的命令行入口：stdin 放 tag，stdout 打要切的 tag。"""
    import subprocess, sys
    from guji_manager.jobs import release_pick as RP
    f = tmp_path / "t.json"
    f.write_text('{"default": "0.8.202"}', encoding="utf-8")
    tags = "\n".join(f"abc\trefs/tags/v0.8.{n}" for n in (201, 202, 203))
    r = subprocess.run([sys.executable, RP.__file__, "cc-C-1", "--target", str(f), "--current", "0.8.201"],
                       input=tags, capture_output=True, text=True)
    assert r.stdout.strip() == "v0.8.202"
    r = subprocess.run([sys.executable, RP.__file__, "cc-C-1", "--target", str(tmp_path / "无"), "--current", "0.8.201"],
                       input=tags, capture_output=True, text=True)
    assert r.stdout.strip() == "v0.8.201" and "保持本机" in r.stderr


def test_hb_note_only_for_abnormal_pick():
    from guji_manager.jobs import runner as R
    R.SELF_UPDATE_NOTE[0] = "目标版本 0.8.202（default）"
    assert R.hb_note("密钥仓：正常") == "密钥仓：正常"
    R.SELF_UPDATE_NOTE[0] = "没取到自领机目标版本名单，保持本机版本"
    assert "自更新：没取到" in R.hb_note("密钥仓：正常")
    R.SELF_UPDATE_NOTE[0] = ""
