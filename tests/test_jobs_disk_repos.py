"""空间紧时清长期不用的书仓检出（_prune_stale_repos）、判能否清（_repo_unsaved），以及 worker.log 截断（_rotate_worker_log）。"""
from __future__ import annotations

import os
import subprocess
import time

import pytest

from guji_manager.jobs import runner as R
from guji_manager.jobs import book_repo as BR

WS = "guji-workspace/96mid1ogzk-si-ku-zong-mu"
ORIGIN = BR.url_of(WS)


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def _book_clone(home, name="96mid1ogzk-si-ku-zong-mu"):
    """造一个像书仓检出的 git 仓：origin 指向 WS_REPOS 里的书仓，已推上去（远端跟踪分支 = 本地 main）。"""
    d = home / name
    d.mkdir()
    _git(d, "init", "-q", "-b", "main")
    (d / "a.txt").write_text("1")
    _git(d, "add", "a.txt")
    _git(d, "commit", "-q", "-m", "init")
    _git(d, "remote", "add", "origin", ORIGIN)
    _git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
    return d


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setattr(R, "REPO_STALE_DAYS", 14)
    return h


def _age(d, days):
    old = time.time() - days * 86400
    stamp = d / ".git" / BR.USED_STAMP
    stamp.touch()
    os.utime(stamp, (old, old))


def test_clean_pushed_clone_is_removable(home):
    d = _book_clone(home)
    assert R._repo_unsaved(d) is None


def test_dirty_or_unpushed_clone_is_kept(home):
    d = _book_clone(home)
    (d / "new.txt").write_text("untracked")
    assert "未提交" in R._repo_unsaved(d)
    (d / "new.txt").unlink()
    (d / "a.txt").write_text("changed")
    assert "未提交" in R._repo_unsaved(d)
    _git(d, "checkout", "-q", "--", "a.txt")
    _git(d, "commit", "-q", "--allow-empty", "-m", "local only")
    assert "只在本地的提交" in R._repo_unsaved(d)


def test_stash_blocks_removal(home):
    d = _book_clone(home)
    (d / "a.txt").write_text("changed")
    _git(d, "stash", "-q")
    assert R._repo_unsaved(d) is not None


def test_ignored_files_block_removal_without_central_marker(home):
    d = _book_clone(home)
    (d / ".gitignore").write_text("output/\n")
    _git(d, "add", ".gitignore")
    _git(d, "commit", "-q", "-m", "ignore")
    _git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
    (d / "output").mkdir()
    (d / "output" / "x.db").write_text("x")
    assert "被忽略" in R._repo_unsaved(d)


def test_prunes_only_stale_clean_clones_oldest_first(home, monkeypatch):
    stale = _book_clone(home, "96mid1ogzk-si-ku-zong-mu")
    _age(stale, 30)
    dirty = _book_clone(home, "dirty-si-ku")
    dirty.rename(home / "dirty-si-ku")   # 同一 origin，名字不同也认
    _git(home / "dirty-si-ku", "remote", "set-url", "origin", ORIGIN)
    (home / "dirty-si-ku" / "new.txt").write_text("keep me")
    _age(home / "dirty-si-ku", 30)
    fresh = _book_clone(home, "fresh-name")
    _git(fresh, "remote", "set-url", "origin", ORIGIN)
    _age(fresh, 1)
    other = home / "manager"          # 别的仓：origin 不是书仓，不碰
    other.mkdir()
    _git(other, "init", "-q")
    _git(other, "remote", "add", "origin", "https://github.com/open-guji/guji-manager")
    _age(other, 99)

    monkeypatch.setattr(R, "_free_gb", lambda: 1.0)   # 始终「盘紧」
    n = R._prune_stale_repos(print, target_gb=8)
    assert n == 1
    assert not stale.exists()
    assert (home / "dirty-si-ku").exists()
    assert fresh.exists()
    assert other.exists()


def test_stops_when_space_recovered(home, monkeypatch):
    a = _book_clone(home, "aaa")
    _git(a, "remote", "set-url", "origin", ORIGIN)
    _age(a, 30)
    monkeypatch.setattr(R, "_free_gb", lambda: 9.0)
    assert R._prune_stale_repos(print, target_gb=8) == 0
    assert a.exists()


def test_rotate_worker_log_keeps_tail_at_line_boundary(home, monkeypatch):
    log = home / ".guji-jobs" / "worker.log"
    log.parent.mkdir()
    lines = [f"line {i:05d} " + "x" * 50 + "\n" for i in range(2000)]
    log.write_text("".join(lines))
    monkeypatch.setattr(R, "LOG_MAX_MB", 0.02)     # ≈20 KB
    monkeypatch.setattr(R, "LOG_KEEP_MB", 0.005)   # ≈5 KB
    freed = R._rotate_worker_log(lambda _m: None)
    text = log.read_text()
    assert freed > 0
    assert len(text) <= int(0.005 * 2**20) + 200
    assert text.endswith(lines[-1])
    first = text.split("\n", 1)[0]
    assert first.startswith("line ") and first.endswith("x" * 50)   # 没截在半行


def test_rotate_worker_log_small_file_untouched(home):
    log = home / ".guji-jobs" / "worker.log"
    log.parent.mkdir()
    log.write_text("short\n")
    assert R._rotate_worker_log(lambda _m: None) == 0
    assert log.read_text() == "short\n"


def test_tight_round_prunes_two_day_old_clean_clone(home, monkeypatch):
    mid = _book_clone(home, "midage")
    _git(mid, "remote", "set-url", "origin", ORIGIN)
    _age(mid, 3)
    new = _book_clone(home, "newer")
    _git(new, "remote", "set-url", "origin", ORIGIN)
    _age(new, 1)
    monkeypatch.setattr(R, "_free_gb", lambda: 1.0)
    assert R._prune_stale_repos(print, target_gb=10) == 0                     # 14 天口径：都不到
    assert R._prune_stale_repos(print, target_gb=10, min_days=R.REPO_STALE_DAYS_TIGHT) == 1
    assert not mid.exists() and new.exists()
