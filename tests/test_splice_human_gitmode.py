"""拼接包人裁承接：git 模式的书账从书仓读（01-01，三国志／后汉书被 splice_gate 误拦）。"""
import json
import subprocess

import pytest

from guji_manager import decisions_client
from guji_manager.datastore import archived, packs
from guji_manager.uid.ledger import make_line

WS = "988gTEST"


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)


@pytest.fixture
def book(tmp_path, monkeypatch):
    remote, repo = tmp_path / "r.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run(["git", "clone", "-q", str(remote), str(repo)], check=True, capture_output=True)
    (repo / "workspace.yaml").write_text(f"id: {WS}\nstorage: git\n", encoding="utf-8")
    d = make_line("01", 1, "x", {"01:1:1:1": 5, "01:1:1:2": 6})
    (repo / "feedback" / "uid").mkdir(parents=True)
    (repo / "feedback" / "uid" / "01.jsonl").write_text(json.dumps(d, ensure_ascii=False) + "\n", encoding="utf-8")
    _git(repo, "checkout", "-q", "-B", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "x")
    _git(repo, "push", "-q", "-u", "origin", "main")
    monkeypatch.setenv("GUJI_WORKSPACE", str(repo))
    monkeypatch.setattr(packs, "_ws_name", lambda: WS)
    monkeypatch.setattr(archived, "git_books", lambda conn=None: {WS})
    rows = [{"u": 6}, {"u": 99}]

    class Client:
        def rows_page(self, ws, **kw):
            return rows, 1, False

    monkeypatch.setattr(decisions_client, "DecisionsClient", Client)
    return repo, rows


def test_reads_ledger_from_book_repo(book):
    _, rows = book
    assert packs._splice_human("01", [1]) == ({6}, {5, 6})
    rows.clear()                                     # 读到 0 条人裁是正常结果
    assert packs._splice_human("01", [1]) == (set(), {5, 6})


def test_unreadable_or_stale_ledger_is_not_a_pass(book, monkeypatch, tmp_path):
    repo, _ = book
    f = repo / "feedback" / "uid" / "01.jsonl"
    f.write_text(f.read_text(encoding="utf-8") * 2, encoding="utf-8")
    with pytest.raises(RuntimeError, match="不一致"):
        packs._splice_human("01", [1])
    with pytest.raises(RuntimeError, match="没有 feedback/uid/02"):
        packs._splice_human("02", [1])
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    with pytest.raises(RuntimeError, match="git 模式"):
        packs._splice_human("01", [1])
