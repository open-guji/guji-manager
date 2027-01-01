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
    monkeypatch.setattr(R, "_repo_codepoints", lambda ws: "codepoints:\n  增: 増\n")
    assert R.codepoints_of("wsg", tmp_path) == {"增": "増"}
    monkeypatch.setattr(R, "_repo_codepoints", lambda ws: None)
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
