"""密钥仓落后检查：分支没上游、网络失败、落后/最新四种情况。"""
import subprocess
import time

from guji_manager.jobs import secrets_age as SA


def _g(cwd, *a, env=None):
    subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                        "PATH": "/usr/bin:/bin:/usr/local/bin", **(env or {})})


def _commit(cwd, name, days_ago):
    (cwd / name).write_text(name)
    ts = f"{int(time.time() - days_ago * 86400)} +0000"
    _g(cwd, "add", ".")
    _g(cwd, "commit", "-qm", name, env={"GIT_AUTHOR_DATE": ts, "GIT_COMMITTER_DATE": ts})


def _mk(tmp_path):
    origin = tmp_path / "origin"
    origin.mkdir()
    _g(origin, "init", "-q", "-b", "main")
    _commit(origin, "gsecrets.py", 5)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    return origin, clone


def test_up_to_date(tmp_path):
    _, clone = _mk(tmp_path)
    assert SA.behind_days(clone)[0] == 0.0 and SA.warning(clone) is None


def test_behind_on_branch_without_upstream(tmp_path):
    origin, clone = _mk(tmp_path)
    _g(clone, "checkout", "-q", "-b", "claude/session-branch")
    _commit(origin, "secrets.env.age", 3)
    days, why = SA.behind_days(clone)
    assert days is not None and 2.9 < days < 3.1, why
    assert "落后" in SA.warning(clone)


def test_recent_main_commit_not_warned(tmp_path):
    origin, clone = _mk(tmp_path)
    _commit(origin, "x", 0.2)
    assert SA.warning(clone) is None


def test_network_failure_uses_last_fetch_and_warns_unknown_when_none(tmp_path):
    origin, clone = _mk(tmp_path)
    _commit(origin, "y", 4)
    _g(clone, "remote", "set-url", "origin", str(tmp_path / "gone"))     # 取不到
    days, why = SA.behind_days(clone)
    assert days == 0.0                                                     # 之前没取过新的：只知道已含已取到的 main
    _g(clone, "update-ref", "-d", "refs/remotes/origin/main")
    days, why = SA.behind_days(clone)
    assert days is None and "判不了" in SA.warning(clone)


def test_no_repo(monkeypatch):
    monkeypatch.setattr(SA, "find_repo", lambda: None)
    assert SA.behind_days()[0] is None and "判不了" in SA.warning()
