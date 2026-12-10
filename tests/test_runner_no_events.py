"""新册中心库无 events 目录：执行方当空事件照跑，只记警告（Book 12-09，WYG 14 单／KX #23267）。"""
import os

from guji_manager.jobs import runner as R


def _job(tmp_path, env=None):
    j = object.__new__(R.Job)
    j.dry, j.spec = False, {"env": env or {}}
    j._cv_roots = lambda: (str(tmp_path / "products"), str(tmp_path / "feedback"))
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    return j


def test_missing_events_dir_allows_and_warns(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    j = _job(tmp_path)
    j._allow_no_events_if_missing()
    assert j.allow_no_events and j.evs[0][1].get("level") == "warn"


def test_events_dir_present_not_allowed(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    (tmp_path / "feedback" / "events").mkdir(parents=True)
    j = _job(tmp_path)
    j._allow_no_events_if_missing()
    assert not getattr(j, "allow_no_events", False) and not j.evs


def test_spec_env_not_trusted(tmp_path, monkeypatch):
    """12-10：单上写 GUJI_ALLOW_NO_EVENTS=1 不再放行（KX #23479）；目录在时 env() 里也被剔掉，目录缺才由执行机自己放。"""
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    (tmp_path / "feedback" / "events").mkdir(parents=True)
    j = _job(tmp_path, {"GUJI_ALLOW_NO_EVENTS": "1"})
    j._allow_no_events_if_missing()
    assert not getattr(j, "allow_no_events", False)
    assert j.evs and j.evs[0][1].get("level") == "warn"       # 提示「不再认」
    j2 = _job(tmp_path / "y", {"GUJI_ALLOW_NO_EVENTS": "1"})  # 目录缺：执行机自己判放行
    j2._allow_no_events_if_missing()
    assert j2.allow_no_events
