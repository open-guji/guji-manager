"""底包预检接进执行机：过期停单并写明页号与起跑步；cv 没有函数／预检出错只告警（CV2 12-23 stale_upstream）。"""
import json
import subprocess
import threading

import pytest

from guji_manager.jobs import base_probe as BP
from guji_manager.jobs import runner as R


def _job(tmp_path, steps_from="char_decide"):
    j = object.__new__(R.Job)
    j.dry = False
    j.spec = {"book": "28", "steps": {"from": steps_from}, "pages": "all", "pipeline": "guji_default"}
    j.dir = tmp_path
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    j._cv_roots = lambda: (str(tmp_path / "products"), str(tmp_path / "fb"))
    j.env = lambda write=False: {}
    return j


def _fake_run(monkeypatch, rc, out="", err=""):
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, rc, out, err))


def test_pages_arg():
    assert BP.pages_arg("all") is None and BP.pages_arg("") is None and BP.pages_arg("auto:x") is None
    assert BP.pages_arg("1,3-5") == [1, 3, 4, 5]


def test_stale_stops_job_with_pages_and_first_step(tmp_path, monkeypatch):
    j = _job(tmp_path)
    d = {"ok": False, "stale_pages": [4, 9], "first_stale_step": "column_warp", "steps": {"column_warp": {"stale": [4, 9]}}, "size_mismatch": {}}
    _fake_run(monkeypatch, 1, json.dumps(d))
    with pytest.raises(R.StageError) as e:
        j.base_check()
    m = str(e.value)
    assert "column_warp" in m and "[4, 9]" in m and "不自动改步骤" in m and e.value.outcome == "blocked"   # 单子的问题，不记机器失败（派单器不冷却机器）


def test_fresh_and_skip_and_error_do_not_stop(tmp_path, monkeypatch):
    j = _job(tmp_path)
    _fake_run(monkeypatch, 0, json.dumps({"ok": True}))
    j.base_check()
    assert any("全部新鲜" in m for m, _ in j.evs)
    _fake_run(monkeypatch, 3, json.dumps({"skipped": "这个 cv 没有 base_check"}))
    j.base_check()
    assert any("底包预检跳过" in m for m, _ in j.evs)
    _fake_run(monkeypatch, 2, json.dumps({"error": "KeyError: x"}))
    j.base_check()
    assert any("出错" in m and kw.get("level") == "warn" for m, kw in j.evs)
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1)))
    j.base_check()
    assert any("没跑成" in m for m, _ in j.evs)


def test_dry_skips(tmp_path):
    j = _job(tmp_path)
    j.dry = True
    j.base_check()
    assert j.evs == []
