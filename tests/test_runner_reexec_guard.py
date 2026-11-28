"""自更新循环保护比拉新之后的目标（11-28：v0.7.19 发后自更新起来的 0.7.18 进程判成循环、不再 exec）。"""
from guji_manager.jobs import runner as R


def _setup(monkeypatch, tmp_path, keys, refresh_ok=True):
    seq = iter(keys)
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "_refresh_runner", lambda: refresh_ok)
    monkeypatch.setattr(R, "_update_key", lambda: next(seq))


def test_new_release_after_self_update_execs(monkeypatch, tmp_path):
    monkeypatch.setenv(R.REEXEC_KEY_ENV, "r1+m18")          # 上次按 0.7.18 自更新起来
    _setup(monkeypatch, tmp_path, ["r1+m19"])               # 拉新后磁盘到 0.7.19
    assert R._self_update() == ("exec", "r1+m19")


def test_refresh_changes_nothing_is_loop(monkeypatch, tmp_path):
    monkeypatch.setenv(R.REEXEC_KEY_ENV, "r1+m18")
    _setup(monkeypatch, tmp_path, ["r1+m18"])               # 拉新没换到东西：不 exec
    assert R._self_update() == ("loop", "r1+m18")


def test_first_update_without_env_execs(monkeypatch, tmp_path):
    monkeypatch.delenv(R.REEXEC_KEY_ENV, raising=False)
    _setup(monkeypatch, tmp_path, ["r1+m19"])
    assert R._self_update()[0] == "exec"


def test_refresh_failure(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [], refresh_ok=False)
    assert R._self_update() == ("fail", None)
