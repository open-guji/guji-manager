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
