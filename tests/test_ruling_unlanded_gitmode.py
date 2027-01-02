"""git 模式的书：中心库里码位表已清，codepoints_of 拉库失败时改取书仓远端，取不到按空表（偏严）。"""
import subprocess
from pathlib import Path

from guji_manager.ops import ruling_unlanded as R


def test_codepoints_of_falls_back_to_repo_then_empty(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise subprocess.CalledProcessError(1, "guji")
    monkeypatch.setattr(R.subprocess, "run", boom)
    from guji_manager.datastore import archived
    monkeypatch.setattr(archived, "git_books", lambda conn=None: {"wsg"})
    monkeypatch.setattr(R, "_repo_codepoints", lambda ws, work=None: "codepoints:\n  增: 増\n")
    assert R.codepoints_of("wsg", tmp_path) == {"增": "増"}
    monkeypatch.setattr(R, "_repo_codepoints", lambda ws, work=None: None)
    assert R.codepoints_of("wsg", tmp_path / "b") == {}


def test_codepoints_of_non_git_book_still_raises(monkeypatch, tmp_path):
    import pytest

    def boom(*a, **k):
        raise subprocess.CalledProcessError(1, "guji")
    monkeypatch.setattr(R.subprocess, "run", boom)
    from guji_manager.datastore import archived
    monkeypatch.setattr(archived, "git_books", lambda conn=None: set())
    with pytest.raises(subprocess.CalledProcessError):
        R.codepoints_of("wsx", tmp_path)


def test_repo_codepoints_clone_failure_raises_not_empty(monkeypatch, tmp_path):
    """书仓克隆不了要报错，不能当空表（空表会多报「未落」）。"""
    import pytest
    from guji_manager.datastore import gitmode
    from guji_manager.ops import ruling_unlanded as R

    import urllib.error, urllib.request
    monkeypatch.setattr(gitmode, "repo_of", lambda ws, d="": "r")

    def boom(req, timeout=0):
        raise urllib.error.HTTPError("u", 500, "x", {}, None)
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(gitmode.GitModeError):
        R._repo_codepoints("wsg", tmp_path)


def test_repo_codepoints_404_means_no_table(monkeypatch, tmp_path):
    import urllib.error, urllib.request
    from guji_manager.datastore import gitmode
    from guji_manager.ops import ruling_unlanded as R
    monkeypatch.setattr(gitmode, "repo_of", lambda ws, d="": "r")

    def nf(req, timeout=0):
        raise urllib.error.HTTPError("u", 404, "x", {}, None)
    monkeypatch.setattr(urllib.request, "urlopen", nf)
    assert R._repo_codepoints("wsg", tmp_path) is None
