"""guji bench merge：页段单合成一条整册结果（cv 的 merge_results 用假的）。"""
import json
import sys
import types
from argparse import Namespace

import pytest

from guji_manager.bench import cli as BC
from guji_manager.jobs import items as ITEMS


def _job(i, status="succeeded"):
    res = {"bench": "cut-2d", "book": "b", "status": "ok", "primary": {"name": "col_exact", "value": 0.9}, "n": 10}
    data = {"result": res, **ITEMS.pack('{"a":1}\n')}
    return {"id": i, "status": status, "results": [{"name": "bench cut-2d · b", "data": data}]}


def _setup(monkeypatch, jobs):
    from guji_manager._cv import jobs_store as JS

    class DB:
        def __call__(self, fn, jid, *a):
            return jobs.get(jid)
    monkeypatch.setattr(JS, "DB", DB)
    mod = types.ModuleType("open_guji_cv.eval.benches.cut")

    def merge_results(dirs, out):
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(json.dumps(_job(0)["results"][0]["data"]["result"]), encoding="utf-8")
    mod.merge_results = merge_results
    monkeypatch.setitem(sys.modules, "open_guji_cv.eval.benches.cut", mod)


def test_merge_ok(monkeypatch, tmp_path, capsys):
    _setup(monkeypatch, {1: _job(1), 2: _job(2)})
    BC.cmd_merge(Namespace(bench=["1", "2"], out=str(tmp_path), publish=False, baseline=False, note=None))
    assert "合并 2 段" in capsys.readouterr().out
    assert list(tmp_path.glob("merge/*/job1/items.jsonl"))


def test_merge_rejects_unfinished(monkeypatch, tmp_path):
    _setup(monkeypatch, {1: _job(1), 2: _job(2, "running")})
    with pytest.raises(SystemExit):
        BC.cmd_merge(Namespace(bench=["1", "2"], out=str(tmp_path), publish=False, baseline=False, note=None))
