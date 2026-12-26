"""bench 跑崩时留现场：guji bench run 的输出文本不能被循环变量顶成 Path（#31780／#31805「现场没留上：TypeError」）。"""
import json

import pytest

from guji_manager.jobs import runner as R


def _job(tmp_path, monkeypatch):
    cls = R.Job
    r = cls.__new__(cls)
    r.dir, r.dry, r.id, r.aid, r.stage = tmp_path, False, 1, 2, "run"
    r.spec = {"bench": {"publish": False}}
    r.events, r.results = [], []

    def db(fn, *a, **k):
        if fn is R.S.add_result:
            r.results.append((a, k))
        return None
    r.db = db
    r.ev = lambda msg, level="info", **k: r.events.append((level, msg))
    r._w = lambda m: None
    r.bench_argv = lambda: ["bench", "run"]
    monkeypatch.setattr(r, "guji", lambda *a, **k: "bench 输出行1\nwrong_admit 3\n", raising=False)
    return r


def test_failed_bench_keeps_scene(tmp_path, monkeypatch):
    r = _job(tmp_path, monkeypatch)
    d = tmp_path / "bench-results" / "cut-gate-cell" / "bk" / "v"
    d.mkdir(parents=True)
    (d / "result.json").write_text(json.dumps({"bench": "cut-gate-cell", "book": "bk", "status": "failed",
                                               "reason": "不可信：缺样本率 16.57% > 5%"}))
    with pytest.raises(R.StageError, match="bench 跑崩"):
        r.run_bench()
    assert not [m for lv, m in r.events if "现场没留上" in m], r.events
    scene = [a for a, _k in r.results if "bench 现场" in a[3]]
    assert scene and any("输出尾" in m for _lv, m in r.events)


def test_keep_failure_logs_traceback(tmp_path, monkeypatch):
    r = _job(tmp_path, monkeypatch)
    got = []
    r.ev = lambda msg, level="info", data=None, **k: got.append((msg, data))
    r.db = lambda *a, **k: (_ for _ in ()).throw(TypeError("boom"))
    r._bench_keep(tmp_path / "bench-results", "x", "跑崩")
    assert "TypeError: boom" in got[0][0] and "Traceback" in got[0][1]["traceback"]
