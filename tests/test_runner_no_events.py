"""新册中心库无 events 目录：执行方当空事件照跑，只记警告（Book 12-09，WYG 14 单／KX #23267）。"""
import os

from guji_manager.jobs import runner as R


def _job(tmp_path, env=None, rows=0):
    j = object.__new__(R.Job)
    j.dry, j.spec = False, {"env": env or {}}
    j.ws = str(tmp_path / "ws")
    j._central_events_rows = lambda: rows
    j._cv_roots = lambda: (str(tmp_path / "products"), str(tmp_path / "feedback"))
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    return j


def test_missing_events_dir_allows_and_warns(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    j = _job(tmp_path)
    j._allow_no_events_if_missing()
    assert j.allow_no_events and any(kw.get("level") == "warn" for _m, kw in j.evs)


def test_events_dir_present_not_allowed(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    (tmp_path / "feedback" / "events").mkdir(parents=True)
    j = _job(tmp_path)
    j._allow_no_events_if_missing()
    assert not getattr(j, "allow_no_events", False)
    assert all(kw.get("level") != "warn" for _m, kw in j.evs)


def test_spec_env_not_trusted(tmp_path, monkeypatch):
    """12-10：单上写 GUJI_ALLOW_NO_EVENTS=1 不再放行（KX #23479）；目录在时 env() 里也被剔掉，目录缺才由执行机自己放。"""
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    (tmp_path / "feedback" / "events").mkdir(parents=True)
    j = _job(tmp_path, {"GUJI_ALLOW_NO_EVENTS": "1"})
    j._allow_no_events_if_missing()
    assert not getattr(j, "allow_no_events", False)
    assert any(kw.get("level") == "warn" for _m, kw in j.evs)  # 提示「不再认」
    j2 = _job(tmp_path / "y", {"GUJI_ALLOW_NO_EVENTS": "1"})  # 目录缺：执行机自己判放行
    j2._allow_no_events_if_missing()
    assert j2.allow_no_events


def test_missing_events_dir_with_prep_humans_fails_for_requeue(tmp_path, monkeypatch):
    """12-16 #27278：准备段报人裁 73 条而 events 目录没落下来 → 环境类失败退回重排，不当空事件照跑。"""
    import pytest
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    j = _job(tmp_path)
    j.prep_human_n = 73
    with pytest.raises(R.StageError) as ei:
        j._allow_no_events_if_missing()
    assert ei.value.outcome == "failed" and ei.value.env is True and "73" in str(ei.value)
    assert not getattr(j, "allow_no_events", False)


def test_prep_humans_zero_or_unknown_still_runs_empty(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    for n in (0, None):
        j = _job(tmp_path)
        j.prep_human_n = n
        j._allow_no_events_if_missing()
        assert j.allow_no_events


def test_missing_events_dir_but_decisions_present_runs(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    (tmp_path / "feedback" / "decisions" / "pending").mkdir(parents=True)
    (tmp_path / "feedback" / "decisions" / "pending" / "a.jsonl").write_text("{}\n")
    j = _job(tmp_path)
    j.prep_human_n = 5
    j._allow_no_events_if_missing()
    assert j.allow_no_events


def test_report_events_file_count(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    d = tmp_path / "feedback" / "events"
    d.mkdir(parents=True)
    (d / "a.jsonl").write_text("{}\n")
    (d / "b.jsonl").write_text("{}\n")
    j = _job(tmp_path)
    j.prep_human_n = 3
    j._allow_no_events_if_missing()
    data = [kw["data"] for _m, kw in j.evs if kw.get("data")][0]
    assert data["events_files"] == 2 and data["events_dir"] is True and data["prep_human"] == 3


def test_prep_human_count():
    out = "x\n人裁 08：按编号 73\n人裁 09：按编号 7\n"
    assert R.prep_human_count(out) == 80
    assert R.prep_human_count("没有") is None


def test_central_has_events_pulls_then_runs(tmp_path, monkeypatch):
    """12-17 EXE2：本机没 events/ 而中心库有事件 → 先补拉，拉到了照常跑、不放 GUJI_ALLOW_NO_EVENTS。"""
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    j = _job(tmp_path, rows=1)
    calls = []

    def guji(*a, **kw):
        calls.append(a)
        (tmp_path / "feedback" / "events").mkdir(parents=True)
        return ""
    j.guji = guji
    j._allow_no_events_if_missing()
    assert calls and calls[0][:2] == ("db", "pull")
    assert not getattr(j, "allow_no_events", False)


def test_central_has_events_pull_still_missing_requeues(tmp_path, monkeypatch):
    import pytest
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    j = _job(tmp_path, rows=1)
    j.guji = lambda *a, **kw: ""
    with pytest.raises(R.StageError) as ei:
        j._allow_no_events_if_missing()
    assert ei.value.env is True and not getattr(j, "allow_no_events", False)


def test_central_unknown_requeues(tmp_path, monkeypatch):
    import pytest
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    j = _job(tmp_path, rows=None)
    with pytest.raises(R.StageError) as ei:
        j._allow_no_events_if_missing()
    assert ei.value.env is True


def _old_cv_job(tmp_path, rows, env=None, n=0, write=True):
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    if write:
        (d / "040.jsonl").write_text("".join(__import__("json").dumps(r) + "\n" for r in rows), encoding="utf-8")
    j = _job(tmp_path, env)
    j.spec.update(book="040", cv="347b9586698da5ce3064b6a9b4d4f85a7fb0a784")
    j.prep_human_n = n
    return j


def test_zero_read_with_human_decisions_is_refused(tmp_path):
    """12-22 QTW #30306：准备段读到 0 条而决定表里有人裁 → 不许跑。"""
    import pytest
    rows = [{"level": "human", "kind": "confirm"}, {"level": "machine", "kind": "confirm"}]
    j = _old_cv_job(tmp_path, rows)
    with pytest.raises(R.StageError) as ei:
        j._gate_old_cv_decisions()
    assert ei.value.outcome == "failed" and not ei.value.env and "1 条" in str(ei.value)


def test_gate_passes_when_read_nonzero_or_no_human_or_waived(tmp_path):
    human = [{"level": "human", "kind": "confirm"}]
    _old_cv_job(tmp_path / "a", human, n=86)._gate_old_cv_decisions()                  # cv 读得到
    _old_cv_job(tmp_path / "b", [{"level": "ai", "kind": "confirm"}])._gate_old_cv_decisions()
    _old_cv_job(tmp_path / "c", human, {"GUJI_ALLOW_OLD_CV_DECISIONS": "1"})._gate_old_cv_decisions()
    _old_cv_job(tmp_path / "d", human, n=None)._gate_old_cv_decisions()                # 没读到数：不拦


def test_gate_asks_central_when_local_decisions_missing(tmp_path):
    import pytest
    j = _old_cv_job(tmp_path / "a", [], write=False)
    j._central_human_decisions = lambda book: 1
    with pytest.raises(R.StageError) as ei:
        j._gate_old_cv_decisions()
    assert "中心库" in str(ei.value) and ei.value.env                                     # 没拉下来＝环境类，退回重排
    j2 = _old_cv_job(tmp_path / "b", [], write=False)
    j2._central_human_decisions = lambda book: 0
    j2._gate_old_cv_decisions()
    j3 = _old_cv_job(tmp_path / "c", [], write=False)
    j3._central_human_decisions = lambda book: None                                     # 问不到：只警告
    j3._gate_old_cv_decisions()
    assert any(kw.get("level") == "warn" for _m, kw in j3.evs)


def test_gate_old_cv_skipped_pull_fails_closed(tmp_path):
    """12-22 #30517：旧 cv 跳过拉决定后，「有没有人裁」只由中心库答：有→配置类失败（不重排）；问不到→环境类失败，不当 0 条照跑；0→放行。"""
    import pytest
    def mk(sub, central):
        j = _old_cv_job(tmp_path / sub, [], write=False, n=None)
        j.prep_cv_old = True
        j._central_human_decisions = lambda book: central
        return j
    with pytest.raises(R.StageError) as ei:
        mk("a", 3)._gate_old_cv_decisions()
    assert not ei.value.env and "太旧" in str(ei.value) and "0.10.68" in str(ei.value)
    with pytest.raises(R.StageError) as ei:
        mk("b", None)._gate_old_cv_decisions()
    assert ei.value.env and "不照跑" in str(ei.value)
    mk("c", 0)._gate_old_cv_decisions()



def test_verify_decisions_complete(tmp_path):
    """12-22 #30289 补：本机人裁行数少于中心库（只漏一部分）→ 整刷一次并退回重排；够了／问不到不拦。"""
    import json
    import pytest
    human = [{"level": "human", "kind": "confirm", "id": str(i)} for i in range(3)]
    j = _old_cv_job(tmp_path / "a", human, n=3)
    j.ws = str(tmp_path / "a")
    (tmp_path / "a" / ".central.json").write_text(json.dumps({"ws": "w1"}), encoding="utf-8")
    calls = []
    j.guji = lambda *a, **k: calls.append(a) or ""
    j._central_human_all = lambda book: 3
    j._verify_decisions_complete()                                   # 够了
    assert not calls
    j._central_human_all = lambda book: None
    j._verify_decisions_complete()                                   # 问不到：不拦
    j._central_human_all = lambda book: 5
    with pytest.raises(R.StageError) as ei:
        j._verify_decisions_complete()
    assert ei.value.env and calls and calls[0][:3] == ("decision", "pull", "w1") and "--full" in calls[0]


def test_decisions_pull_failure_is_fatal_in_strict_mode(monkeypatch, tmp_path):
    """GUJI_DECISIONS_STRICT=1（执行机）：拉决定失败＝失败；缺省仍只警告。"""
    import pytest
    from guji_manager import cli_db, decisions_sync

    def boom(*a, **k):
        raise RuntimeError("500")
    monkeypatch.setattr(decisions_sync, "pull", boom)
    monkeypatch.delenv("_GUJI_DECISIONS_STRICT", raising=False)
    monkeypatch.delenv("GUJI_DECISIONS_STRICT", raising=False)
    assert "error" in cli_db._decisions_pull(tmp_path, "main")
    monkeypatch.setenv("_GUJI_DECISIONS_STRICT", "1")
    with pytest.raises(SystemExit):
        cli_db._decisions_pull(tmp_path, "main")
    monkeypatch.delenv("_GUJI_DECISIONS_STRICT")
    monkeypatch.setenv("GUJI_DECISIONS_STRICT", "1")                # 旧名 12-28 起设了报错
    with pytest.raises(SystemExit, match="GUJI_DECISIONS_STRICT"):
        cli_db._decisions_pull(tmp_path, "main")


def test_fail_tail_records_signal_and_tail():
    """命令失败：输出尾 20 行和信号名进事件（12-22 #30599 OOM 只剩一行返回码 1）。"""
    from guji_manager.jobs import runner as R
    evs = []

    class Stub:
        def ev(self, msg, level="info", **kw):
            evs.append((level, msg))

    cls = [v for k, v in vars(R).items() if isinstance(v, type) and hasattr(v, "_fail_tail")][0]
    cls._fail_tail(Stub(), ["/x/guji", "pipeline", "guji_default"], -9, [f"line {i}\n" for i in range(30)])
    lvl, msg = evs[0]
    assert lvl == "warn" and "SIGKILL" in msg and "line 29" in msg and "line 9\n" not in msg and "line 10" in msg
    evs.clear()
    cls._fail_tail(Stub(), ["/x/guji", "a"], 1, ["boom\n"])
    assert "信号" not in evs[0][1] and "boom" in evs[0][1]


def test_tail_event_records_last_lines():
    from guji_manager.jobs import runner as R
    evs = []

    class Stub:
        def ev(self, msg, level="info", **kw):
            evs.append((level, msg))

    cls = [v for k, v in vars(R).items() if isinstance(v, type) and hasattr(v, "_tail_event")][0]
    cls._tail_event(Stub(), "输出尾", "\n".join(f"l{i}" for i in range(100)), 40)
    lvl, msg = evs[0]
    assert lvl == "warn" and "l99" in msg and "l60" in msg and "l59" not in msg
    evs.clear()
    cls._tail_event(Stub(), "输出尾", "", 40)
    assert not evs


def _gate_obj(tmp_path, spec, rows, cv_ver="0.12.13.dev1+gabc"):
    from guji_manager.jobs import runner as R
    cls = [v for k, v in vars(R).items() if isinstance(v, type) and hasattr(v, "gate_no_geom")][0]
    evs = []

    class Stub:
        dry = False

        def ev(self, msg, level="info", **kw):
            evs.append((level, msg))

        def _cv_roots(self):
            return str(tmp_path / "p"), str(tmp_path / "fb")
    s = Stub()
    s.spec, s.cv_ver = spec, cv_ver
    f = tmp_path / "fb" / "verdicts/char-segmentation/manual-cells/items.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("\n".join(__import__("json").dumps(r) for r in rows), encoding="utf-8")
    return cls, s, evs


def _pin(page, geom=False):
    r = {"status": "active", "anchor": {"book": "1", "page": page, "col": 6}, "input": {"column_basis": {}}}
    if geom:
        r["input"]["column_basis"]["geom"] = {"x": 1}
    return r


def test_gate_no_geom_blocks_and_allows(tmp_path):
    import pytest
    from guji_manager.jobs.runner import StageError
    spec = {"kind": "rerun", "book": "1", "pages": "3,4,47", "steps": {"from": "border_detect", "to": "row_segment"}, "params": None}
    cls, s, _ = _gate_obj(tmp_path, spec, [_pin(47), _pin(5)])
    with pytest.raises(StageError) as e:
        cls.gate_no_geom(s)
    assert "1:47:6" in str(e.value) and "1:5:6" not in str(e.value) and "submitted_with" in str(e.value)
    # allow 放行；有 geom 放行；waiver 放行
    s.spec = {**spec, "params": {"row_segment": {"manual_nogeom": "allow"}}}
    cls.gate_no_geom(s)
    s.spec = {**spec, "waivers": {"no_geom": {"why": "x"}}}
    cls.gate_no_geom(s)
    cls2, s2, _ = _gate_obj(tmp_path / "b", spec, [_pin(47, geom=True)])
    cls2.gate_no_geom(s2)


def test_gate_no_geom_old_cv_and_errors(tmp_path):
    spec = {"kind": "rerun", "book": "1", "pages": "47", "steps": {"from": "border_detect", "to": "row_segment"}}
    cls, s, _ = _gate_obj(tmp_path, spec, [_pin(47)], cv_ver="0.10.35")
    cls.gate_no_geom(s)                      # cv < 0.11 不拦
    cls2, s2, evs = _gate_obj(tmp_path / "c", spec, [_pin(47)])
    s2._cv_roots = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    cls2.gate_no_geom(s2)                    # 检查自己出错只告警
    assert evs and evs[0][0] == "warn"


def test_prep_pull_info_parses_scan_and_reason():
    inc = '== cv\nx\n== db-pull\n{\n "ws": "w",\n "scan": "incremental",\n "changed_files": 3,\n "patched": 2,\n "fetched": 5,\n "reused": 40\n}\n== 建字形库\n'
    assert R.prep_pull_info(inc) == {"scan": "incremental", "changed_files": 3, "patched": 2, "fetched": 5, "reused": 40}
    full = '== db-pull\n{\n "scan": "full",\n "pull_why": "fallback",\n "fetched": 900\n}\n== x\n "scan": "incremental"\n'
    assert R.prep_pull_info(full) == {"scan": "full", "pull_why": "fallback", "fetched": 900}
    assert R.prep_pull_info("== cv\n没有拉库段\n") == {}


def test_gate_glyph_store(tmp_path):
    import pytest
    from guji_manager.jobs import runner as R

    class Stub:
        dry = False
        ws = str(tmp_path)

        def ev(self, *a, **k):
            pass
    s = Stub()
    s.spec = {"kind": "rerun", "book": "bk", "book_overrides": {"glyph_pin": 13}}
    with pytest.raises(R.StageError) as e:
        R.Job.gate_glyph_store(s)
    assert "glyph-g13.db" in str(e.value) and "db pull" in str(e.value)
    (tmp_path / "output").mkdir()
    (tmp_path / "output" / "glyph-g13.db").write_bytes(b"x")
    R.Job.gate_glyph_store(s)                                              # 有库放行
    s.spec = {"kind": "rerun", "book": "bk", "book_overrides": {}}
    s.ws = str(tmp_path / "nowhere")
    R.Job.gate_glyph_store(s)                                              # 没钉且读不到钉子：只告警不拦（新书）

def test_verify_decisions_complete_after_full_pull_ok(tmp_path):
    """12-22 #30776：整刷后本机补齐到不少于中心库就继续（中心库就地改册名的行增量取不到，重排换机器也一样缺）；整刷后仍少才退回重排。"""
    import json
    f = None
    human = [{"level": "human", "kind": "confirm", "id": str(i)} for i in range(3)]
    j = _old_cv_job(tmp_path / "a", human, n=3)
    j.ws = str(tmp_path / "a")
    (tmp_path / "a" / ".central.json").write_text(json.dumps({"ws": "w1"}), encoding="utf-8")
    _prod, fb = j._cv_roots()
    f = __import__("pathlib").Path(fb) / "decisions" / f"{j.spec['book']}.jsonl"

    def full_pull(*a, **k):
        with f.open("a", encoding="utf-8") as fh:
            for i in (10, 11):
                fh.write(json.dumps({"level": "human", "kind": "confirm", "id": str(i)}) + "\n")
        return ""
    j.guji = full_pull
    j._central_human_all = lambda book: 5
    j._verify_decisions_complete()                                   # 整刷后 5≥5：不拦


def test_res_sample_peaks_and_warn_rate_limited(tmp_path, monkeypatch):
    """心跳每拍采资源：记最低可用内存／最高 cgroup 内存／最低盘余，低于阈值写 warn，10 分钟内不重复（12-22 脉经 6 #30810 整机重启查不出原因）。"""
    j = _job(tmp_path)
    seq = iter([{"mem_avail_mb": 9000, "disk_free_gb": 20.0, "cg_mem_mb": 4000},
                {"mem_avail_mb": 800, "disk_free_gb": 19.0, "cg_mem_mb": 11000},
                {"mem_avail_mb": 700, "disk_free_gb": 18.0, "cg_mem_mb": 12000},
                {"mem_avail_mb": 900, "disk_free_gb": 18.0, "cg_mem_mb": 9000}])
    monkeypatch.setattr(R, "_resources", lambda: next(seq))
    for _ in range(3):
        j._res_sample()
    assert j._res_peak == {"mem_avail_mb": 700, "disk_free_gb": 18.0, "cg_mem_mb": 12000}
    warns = [m for m, kw in j.evs if kw.get("level") == "warn"]
    assert len(warns) == 1 and "资源告警" in warns[0] and "800" in warns[0]
    j._res_report()
    assert "min_mem_avail_mb 700" in j.evs[-1][0]
