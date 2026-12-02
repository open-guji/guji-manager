"""`guji-manager check`：没装 cv、启动不了、不兼容要分得开；--json 总能解析，原有的键不变。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from guji_manager import cli
from guji_manager import pipeline as P

KEYS = {"manager", "pipeline", "ok", "why"}


def _check_json(capsys) -> tuple[int, dict]:
    rc = cli.main(["check", "--json"])
    d = json.loads(capsys.readouterr().out)
    assert KEYS <= set(d)
    assert "cv_version" in d["pipeline"]
    return rc, d


@pytest.mark.parametrize("value", [None, "", "  "])
def test_empty_cv_bin_means_unset(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("GUJI_CV_BIN", raising=False)
    else:
        monkeypatch.setenv("GUJI_CV_BIN", value)
    assert P.cv_bin() == "guji-cv"


def test_empty_cv_bin_runs_default_command(monkeypatch):
    """空串要真的落到缺省命令上（Windows 上原先报 WinError 87）。"""
    seen = []
    monkeypatch.setenv("GUJI_CV_BIN", "")
    monkeypatch.setattr(P.subprocess, "run", lambda cmd, **kw: seen.append(cmd))
    P.run(["version"])
    assert seen == [["guji-cv", "version"]]


def test_json_not_installed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GUJI_CV_BIN", str(tmp_path / "no-such-guji-cv"))
    rc, d = _check_json(capsys)
    assert rc == 3
    assert (d["ok"], d["status"], d["pipeline"]["cv_version"]) == (False, "not_installed", None)
    assert "没装 open-guji-cv" in d["why"]


def test_text_not_installed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GUJI_CV_BIN", str(tmp_path / "no-such-guji-cv"))
    assert cli.main(["check"]) == 3
    out = capsys.readouterr().out
    assert "没装 open-guji-cv" in out and "GUJI_CV_BIN" in out and "契约 v" not in out


def test_json_cannot_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GUJI_CV_BIN", str(tmp_path))      # 指到目录：找到了，但启动不了
    rc, d = _check_json(capsys)
    assert (rc, d["ok"], d["status"]) == (3, False, "cannot_run")


def _fake_result(monkeypatch, rc, stderr):
    monkeypatch.setattr(P, "run", lambda *a, **kw: subprocess.CompletedProcess([], rc, "", stderr))


def test_json_cv_crashes(monkeypatch, capsys):
    """只装 wheel、没解资源包的 cv 一跑就抛异常：不能说成「契约 v0 不兼容」。"""
    _fake_result(monkeypatch, 1, "Traceback (most recent call last):\n  ...\nFileNotFoundError: config/near_groups/v2.json\n")
    rc, d = _check_json(capsys)
    assert (rc, d["ok"], d["status"]) == (3, False, "cannot_run")
    assert "near_groups/v2.json" in d["why"] and "资源包" in d["why"]


def test_json_old_cv_without_version_cmd_is_incompatible(monkeypatch, capsys):
    _fake_result(monkeypatch, 2, "usage: guji\nguji: error: invalid choice: 'version'\n")
    rc, d = _check_json(capsys)
    assert (rc, d["status"], d["pipeline"]["contract_version"]) == (1, "incompatible", 0)


@pytest.mark.parametrize("contract, rc, status", [(1, 0, "ok"), (99, 1, "incompatible")])
def test_json_installed(monkeypatch, capsys, contract, rc, status):
    info = {"cv_version": "9.9.9", "cv_commit": None, "contract_version": contract, "steps": []}
    monkeypatch.setattr(cli, "pipeline_version", lambda: info)
    got, d = _check_json(capsys)
    assert (got, d["status"], d["ok"], d["pipeline"]) == (rc, status, rc == 0, info)
    assert bool(d["why"]) == (rc != 0)


@pytest.mark.parametrize("args", [["--json"], []])
def test_check_survives_non_utf8_stdout(tmp_path, args):
    """输出接管道、编码不是 UTF-8 时（Windows 常见 cp1252）也不能抛 UnicodeEncodeError。"""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0",
           "GUJI_CV_BIN": str(tmp_path / "no-such-guji-cv")}
    p = subprocess.run([sys.executable, "-c", "import sys; from guji_manager.cli import main; sys.exit(main(sys.argv[1:]))",
                        "check", *args], env=env, capture_output=True, cwd=Path(__file__).resolve().parents[1])
    assert p.returncode == 3, p.stderr
    assert b"Traceback" not in p.stderr
    if args:
        assert json.loads(p.stdout)["status"] == "not_installed"
