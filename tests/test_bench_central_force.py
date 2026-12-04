"""bench 拉中心库到自己的一次性副本时带 --force（#18736 汉书 workspace.yaml 本地改动整单缺资源）。"""
import subprocess
from pathlib import Path

from guji_manager.bench import resources as R


def _run(monkeypatch, tmp_path, dh):
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, "{}", "")
    monkeypatch.setattr(R.subprocess, "run", fake)
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: {"ws": "x", "branch": "main"})
    monkeypatch.setattr("guji_manager._cv.data_home", lambda: tmp_path / "home")
    R.central(tmp_path / "ws", dh, glyph=False)
    return seen["cmd"]


def test_bench_copy_pulls_with_force(monkeypatch, tmp_path):
    assert "--force" in _run(monkeypatch, tmp_path, tmp_path / "bench-dh")


def test_own_home_no_force(monkeypatch, tmp_path):
    assert "--force" not in _run(monkeypatch, tmp_path, tmp_path / "home")


def test_exp_branch_dir_escaped(monkeypatch, tmp_path):
    """实验分支名带 /：数据目录按 cv central_data_dir 转成 __（12-04 CV3 exp/GUJI-783 书配置判缺）。"""
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "{}", ""))
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: {"ws": "x", "branch": "exp/GUJI-1"})
    monkeypatch.setattr("guji_manager._cv.data_home", lambda: tmp_path / "home")
    (tmp_path / "home" / "exp__GUJI-1" / "x").mkdir(parents=True)
    info = {}
    d = R.central(tmp_path / "ws", tmp_path / "bench-dh", glyph=False, info=info)
    assert d == tmp_path / "bench-dh" / "exp__GUJI-1" / "x"
    assert info["home_copy"] == str(tmp_path / "home" / "exp__GUJI-1" / "x")
    assert R.branch_data_dir(tmp_path, {"ws": "x"}) == tmp_path / "main" / "x"
