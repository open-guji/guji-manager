"""跑管线实际 import 的 cv 检出（RUNNER_ROOT，可能不是 /opt/guji-cv-seed）要被当作种子仓：切 cv、核对、准备脚本都认它。"""
import subprocess

from guji_manager.jobs import runner


def test_seed_is_imported_cv(tmp_path, monkeypatch):
    cv = tmp_path / "open-guji-cv"
    cv.mkdir()
    subprocess.run(["git", "init", "-q", str(cv)], check=True)
    monkeypatch.delenv("GUJI_JOBS_SEED", raising=False)
    monkeypatch.setattr(runner, "RUNNER_ROOT", cv)
    monkeypatch.setattr(runner, "SEED", tmp_path / "seed")
    assert runner._seed() == cv


def test_seed_explicit_env_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_JOBS_SEED", str(tmp_path))
    monkeypatch.setattr(runner, "SEED", tmp_path)
    assert runner._seed() == tmp_path


def test_seed_falls_back_when_not_git(monkeypatch, tmp_path):
    monkeypatch.delenv("GUJI_JOBS_SEED", raising=False)
    monkeypatch.setattr(runner, "RUNNER_ROOT", tmp_path / "nogit")
    assert runner._seed() == runner.SEED
