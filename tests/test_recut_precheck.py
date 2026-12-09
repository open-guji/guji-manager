"""guji recut-precheck 的纯函数与注入式整体（GM4 12-06）。"""
import os
import time
from guji_manager import recut_precheck as R


def _pin(i, geom=True, status="active", col=3):
    cb = {"geom": {"v": 1}} if geom else {}
    return {"id": i, "status": status, "anchor": {"book": "19", "page": 2, "col": col}, "input": {"column_basis": cb}}


def test_no_geom_pins():
    rows = [_pin("a"), _pin("b", geom=False), _pin("c", geom=False, status="retired"), _pin("d", geom=False, col=None)]
    assert [r["id"] for r in R.no_geom_pins(rows)] == ["b"]
    assert R.no_geom_pins(rows, {"20"}) == []


def test_stain_fit_verdict():
    assert R.stain_fit_verdict({"id": "x", "params": {"seal_detect": {"stain_fit": False}}}, "x")[0] == "ok"
    assert R.stain_fit_verdict({"id": "96mid1ogzk"}, "vol06")[0] == "fail"
    assert R.stain_fit_verdict({"book_id": "96mid1ogzk", "seal_detect": {"stain_fit": True}}, "vol06")[0] == "fail"
    assert R.stain_fit_verdict({"book_id": "96mid1ogzk", "seal_detect": {"stain_fit": False}}, "vol06")[0] == "ok"
    assert R.stain_fit_verdict({"id": "19"}, "19")[0] == "warn"


def _touch(p, t):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}")
    os.utime(p, (t, t))


def test_dual_dirs(tmp_path):
    now = time.time()
    _touch(tmp_path / "a/seed_admit/1.json", now)
    _touch(tmp_path / "a/char_decide/1.json", now - 100)
    _touch(tmp_path / "b/seed_admit/1.json", now - 100)
    _touch(tmp_path / "b/char_decide/1.json", now)
    _touch(tmp_path / "c/char_decide/1.json", now)
    assert {b: lv for b, lv, _ in R.dual_dirs(tmp_path, ["a", "b", "c"])} == {"a": "fail", "b": "warn"}


def test_run_injected(tmp_path, capsys):
    rows = [_pin("p1", geom=False)]
    assert R.run(None, ["19"], rows=rows, cfgs={"19": {"id": "19"}}, products=tmp_path) == 1
    out = capsys.readouterr().out
    assert "缺 geom" in out and "19:2:3" in out
    assert R.run(None, ["19"], rows=[_pin("p2")], cfgs={"19": {"id": "19"}}, products=tmp_path) == 0


def test_cmd_exits_nonzero_on_fail(monkeypatch):
    import argparse, pytest
    monkeypatch.setattr(R, "run", lambda ws, books=None: 1)
    with pytest.raises(SystemExit) as e:
        R.cmd_recut_precheck(argparse.Namespace(workspace="/x", books=None))
    assert e.value.code == 1


def test_cfg_error_not_swallowed(tmp_path, capsys, monkeypatch):
    import sys, types
    boom = types.SimpleNamespace(book_config_effective=lambda p: (_ for _ in ()).throw(FileNotFoundError("组配置 wenyuange 缺")),
                                 book_yaml_path=lambda b: b)
    monkeypatch.setitem(sys.modules, "guji_manager._cv", boom)
    assert R.run(None, ["19"], rows=[], products=tmp_path) == 1
    assert "读不到册配置" in capsys.readouterr().out
