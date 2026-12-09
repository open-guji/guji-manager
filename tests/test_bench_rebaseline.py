# -*- coding: utf-8 -*-
import json
from types import SimpleNamespace as NS

import pytest

from guji_manager.bench import cli as C

SHA = "09c4a593ccc566fa7830291992a1ca95ecffc63d"
OLD = "8e3fece6" + "0" * 32


def _a(tmp_path, **kw):
    d = dict(bench=["cut-2d", "cut-gate"], books=["b1", "b2"], cv="v0.10.33", dataset_ref=SHA, manager_min="0.7.98",
             control_ref=None, publish=False, baseline=False, vol=None, params=None, arg=None, label=None, note=None,
             why=None, out=str(tmp_path), promote_out=None, dry_run=False, job=False, priority=100, again=False)
    d.update(kw)
    return NS(**d)


def test_requires_full_sha_and_min(tmp_path):
    with pytest.raises(SystemExit, match="40 位"):
        C.cmd_rebaseline(_a(tmp_path, dataset_ref="09c4a593c"))
    with pytest.raises(SystemExit, match="--manager-min"):
        C.cmd_rebaseline(_a(tmp_path, manager_min=None))
    with pytest.raises(SystemExit, match="已发版 tag"):
        C.cmd_rebaseline(_a(tmp_path, cv="dev"))
    with pytest.raises(SystemExit, match="--publish"):
        C.cmd_rebaseline(_a(tmp_path, baseline=True))


def test_submits_in_bench_book_order_and_writes_manifest(tmp_path, monkeypatch):
    seen = []

    def fake(a, raws):
        seen.append([(r["bench"]["id"], r["bench"]["book"], r["bench"]["dataset"], r["cv"]) for r in raws])
        base = 100 * len(seen)
        return [base + i for i in range(len(raws))]

    monkeypatch.setattr(C, "_submit_raw", fake)
    out = tmp_path / "m.json"
    C.cmd_rebaseline(_a(tmp_path, promote_out=str(out), control_ref=OLD))
    assert seen[0] == [("cut-2d", "b1", SHA, "v0.10.33"), ("cut-2d", "b2", SHA, "v0.10.33"),
                       ("cut-gate", "b1", SHA, "v0.10.33"), ("cut-gate", "b2", SHA, "v0.10.33")]
    assert all(x[2] == OLD for x in seen[1])
    man = json.loads(out.read_text(encoding="utf-8"))
    assert [j["id"] for j in man["jobs"]] == [100, 101, 102, 103]
    assert man["jobs"][2] == {"id": 102, "bench": "cut-gate", "book": "b1", "gold": SHA}
    assert [j["id"] for j in man["arms"]["control"]["jobs"]] == [200, 201, 202, 203]
