"""12-28：同一 book-text 检出同时开两个 swap worktree（后汉书 03／02 干跑并行），分支名不许撞。"""
import subprocess
from pathlib import Path

from guji_manager.swap import booktext as B


def _g(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(cwd)})


def test_two_worktrees_same_src_do_not_clash(tmp_path):
    src = tmp_path / "bt"
    src.mkdir()
    _g(src, "init", "-q", "-b", "dev")
    (src / "a.txt").write_text("x")
    _g(src, "add", "."); _g(src, "commit", "-qm", "i")
    _g(src, "update-ref", "refs/remotes/origin/dev", "HEAD")
    w1, w2 = tmp_path / "bt-s02", tmp_path / "bt-s03"
    B._worktree(src, w1, fetch=False)
    B._worktree(src, w2, fetch=False)          # 以前这里 fatal: cannot force update the branch
    assert (w1 / ".git").exists() and (w2 / ".git").exists()
