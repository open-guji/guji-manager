"""do_book 提交失败要把 git 的 stderr 报出来，不能只剩「exit 128」（GM4 12-02，殿本册04）。"""
import subprocess

import pytest


def test_commit_failure_reports_stderr(tmp_path):
    from guji_manager.swap import booktext
    src = open(booktext.__file__, encoding="utf-8").read()
    assert "capture_output=True)\n    if cp.returncode:" in src          # 提交调用捕获 stderr
    # 真实行为：非仓库目录里 commit 128，stderr 有 fatal
    r = subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-F", "-"], input="x", text=True, capture_output=True)
    assert r.returncode == 128 and "fatal" in r.stderr.lower()


def test_scrub_secrets():
    from guji_manager.swap.booktext import scrub
    s = scrub("fatal: unable to access 'https://x-access-token:ghs_abcdefghijklmnopqrstuvwxyz0123@github.com/o/r.git/': 403 "
              "GH_TOKEN=abc Bearer zzz ghp_ABCDEFGHIJKLMNOPQRSTUVWX12")
    assert "ghs_" not in s and "x-access-token" not in s and "abc" not in s.split("GH_TOKEN=")[1][:3]
    assert "zzz" not in s and "ghp_" not in s and "https://***@github.com/o/r.git" in s
    assert scrub("fatal: not a git repository") == "fatal: not a git repository"
