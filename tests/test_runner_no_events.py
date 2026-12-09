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


def test_events_dir_present_or_explicit_untouched(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_NO_EVENTS", raising=False)
    (tmp_path / "feedback" / "events").mkdir(parents=True)
    j = _job(tmp_path)
    j._allow_no_events_if_missing()
    assert not getattr(j, "allow_no_events", False) and not j.evs
    j = _job(tmp_path / "x", {"GUJI_ALLOW_NO_EVENTS": "0"})
    j._allow_no_events_if_missing()
    assert not getattr(j, "allow_no_events", False)
