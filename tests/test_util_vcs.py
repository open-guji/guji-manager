import subprocess

import pytest

from guji_manager.util import vcs


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "古籍.txt").write_text("x", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    return tmp_path


def test_git_quotepath_off(repo):
    r = vcs.git(repo, "ls-files")
    assert r.returncode == 0 and r.stdout.strip() == "古籍.txt"


def test_git_check_raises(repo):
    with pytest.raises(vcs.GitError) as e:
        vcs.git(repo, "rev-parse", "--verify", "no-such-ref")
    assert e.value.returncode != 0 and "rev-parse" in str(e.value)
    assert vcs.git(repo, "rev-parse", "--verify", "no-such-ref", check=False).returncode != 0


def test_git_bytes(repo):
    r = vcs.git(repo, "ls-files", "-z", text=False)
    assert isinstance(r.stdout, bytes) and r.stdout.rstrip(b"\0").decode() == "古籍.txt"


def test_git_env(repo, monkeypatch):
    seen = {}

    def run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(vcs.subprocess, "run", run)
    vcs.git(repo, "status")
    assert seen["cmd"][:3] == ["git", "-c", "core.quotePath=false"]
    assert seen["kw"]["env"]["LC_ALL"] == "C" and seen["kw"]["env"]["GIT_TERMINAL_PROMPT"] == "0"
    vcs.git(repo, "status", harden=False)
    assert seen["cmd"] == ["git", "-C", str(repo), "status"] and "env" not in seen["kw"]
