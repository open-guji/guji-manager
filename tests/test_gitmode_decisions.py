"""git 模式书仓：单字决定必须落在 cv 读的 <书仓>/feedback/decisions（01-01 康熙漏读人裁）。"""
import json
import subprocess

import pytest

from guji_manager import decisions_sync
from guji_manager.datastore import gitmode

WS = "988gTEST"


def _git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          check=True, capture_output=True, text=True).stdout


def _repo(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "workspace.yaml").write_text(f"id: {WS}\nstorage: git\n", encoding="utf-8")
    return repo


class _Client:
    def __init__(self, rows):
        self.rows = rows

    def rows_page(self, ws, **kw):
        return self.rows, 1, False


def test_decisions_go_into_book_repo(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "dh"))
    root, pend = decisions_sync._dirs(repo, WS, "main")
    assert root == repo / "feedback" / "decisions" and pend == root / "pending"


def test_old_cv_fallback_same_place(tmp_path, monkeypatch):
    """rerun_prep 给旧 cv 放的 .central.json＋数据目录软链：决定仍落书仓，数据目录读到同一份。"""
    repo = _repo(tmp_path)
    home = tmp_path / "dh"
    monkeypatch.setenv("GUJI_DATA_HOME", str(home))
    (repo / ".central.json").write_text(json.dumps({"ws": WS, "branch": "main", "git_fallback": True}), encoding="utf-8")
    (home / "main").mkdir(parents=True)
    (home / "main" / WS).symlink_to(repo, target_is_directory=True)
    root, _ = decisions_sync._dirs(repo, WS, "main")
    root.mkdir(parents=True)
    (root / "01.jsonl").write_text("{}\n", encoding="utf-8")
    assert (home / "main" / WS / "feedback" / "decisions" / "01.jsonl").is_file()


def test_cache_is_not_committed(tmp_path):
    repo = _repo(tmp_path)
    gitmode.ignore_decisions(repo)
    (repo / "feedback" / "decisions").mkdir(parents=True)
    (repo / "feedback" / "decisions" / "01.jsonl").write_text("{}\n", encoding="utf-8")
    assert "decisions" not in _git(repo, "status", "--porcelain", "-uall")


def test_missing_cache_with_central_rows_stops(tmp_path):
    repo = _repo(tmp_path)
    with pytest.raises(gitmode.GitModeError):
        decisions_sync.require_decisions(repo, client=_Client([{"u": 1}]))
    decisions_sync.require_decisions(repo, client=_Client([]))          # 中心库也没有：放行
    (repo / "feedback" / "decisions").mkdir(parents=True)
    (repo / "feedback" / "decisions" / "01.jsonl").write_text("{}\n", encoding="utf-8")
    decisions_sync.require_decisions(repo, client=_Client([{"u": 1}]))  # 有缓存：放行
