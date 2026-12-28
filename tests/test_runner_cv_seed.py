"""管线 venv 实际 import 的 cv 检出（不是 runner 进程自己的、也不一定是 /opt/guji-cv-seed）要被当作种子仓。"""
import subprocess

from guji_manager.jobs import runner


def _fake_venv(tmp_path, cv):
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    py = venv / "bin" / "python"
    py.write_text(f"#!/bin/sh\necho {cv}/open_guji_cv/__init__.py\n")
    py.chmod(0o755)
    return venv


def test_seed_is_venv_imported_cv(tmp_path, monkeypatch):
    cv = tmp_path / "open-guji-cv"
    (cv / "open_guji_cv").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(cv)], check=True)
    monkeypatch.delenv("GUJI_JOBS_SEED", raising=False)
    monkeypatch.setattr(runner, "VENV", _fake_venv(tmp_path, cv))
    monkeypatch.setattr(runner, "SEED", tmp_path / "seed")
    monkeypatch.setattr(runner, "RUNNER_ROOT", tmp_path / "other")   # runner 自己的 cv 不算
    monkeypatch.setattr(runner, "_venv_cv_cache", {})
    assert runner._seed() == cv.resolve()


def test_seed_explicit_env_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_JOBS_SEED", str(tmp_path))
    monkeypatch.setattr(runner, "SEED", tmp_path)
    assert runner._seed() == tmp_path


def test_seed_falls_back_when_no_venv(monkeypatch, tmp_path):
    monkeypatch.delenv("GUJI_JOBS_SEED", raising=False)
    monkeypatch.setattr(runner, "VENV", tmp_path / "nope")
    monkeypatch.setattr(runner, "_venv_cv_cache", {})
    assert runner._seed() == runner.SEED


def test_verify_cv_stops_when_venv_cv_differs(tmp_path, monkeypatch):
    import pytest
    cv = tmp_path / "open-guji-cv"
    (cv / "open_guji_cv").mkdir(parents=True)
    g = lambda d, *a: subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    g(cv, "init", "-q"); g(cv, "config", "user.email", "a@b"); g(cv, "config", "user.name", "x")
    (cv / "f").write_text("1"); g(cv, "add", "f"); g(cv, "commit", "-qm", "one")
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(cv), str(seed)], check=True)
    monkeypatch.setenv("GUJI_JOBS_SEED", str(seed))
    monkeypatch.setattr(runner, "SEED", seed)
    monkeypatch.setattr(runner, "VENV", _fake_venv(tmp_path, cv))
    monkeypatch.setattr(runner, "_venv_cv_cache", {})
    j = object.__new__(runner.Job)
    j.dry, j.spec, j.events = False, {"cv": g(seed, "rev-parse", "HEAD")}, []
    j.ev = lambda m, **k: j.events.append(m)
    with pytest.raises(runner.StageError) as e:
        j.verify_cv()
    assert "不是切版本的" in str(e.value)
