"""BR.discover：WS_REPOS 没登记的书，按本机书仓的 origin 找 ws_repo（GM1 12-06）。"""
import subprocess

from guji_manager.jobs import book_repo as BR


def _mk(home, name, url):
    d = home / name
    d.mkdir()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    subprocess.run(["git", "-C", str(d), "remote", "add", "origin", url], check=True)
    return d


def test_discover_from_local_origin(tmp_path):
    _mk(tmp_path, "99zzzzzzzz-xin-shu", "https://github.com/guji-workspace/99zzzzzzzz-xin-shu.git")
    assert BR.discover("99zzzzzzzz", home=tmp_path) == "guji-workspace/99zzzzzzzz-xin-shu"


def test_discover_two_local_repos_gives_none(tmp_path, monkeypatch):
    _mk(tmp_path, "99zzzzzzzz-a", "https://github.com/guji-workspace/99zzzzzzzz-a")
    _mk(tmp_path, "99zzzzzzzz-b", "git@github.com:guji-workspace/99zzzzzzzz-b.git")
    real = BR._run

    def run(argv, **k):
        assert argv[0] != "gh", "不该走到 gh 搜索"
        return real(argv, **k)
    monkeypatch.setattr(BR, "_run", run)
    assert BR.discover("99zzzzzzzz", home=tmp_path) is None


def test_discover_ignores_other_org(tmp_path, monkeypatch):
    _mk(tmp_path, "99zzzzzzzz-x", "https://github.com/someone/99zzzzzzzz-x")
    real = BR._run
    monkeypatch.setattr(BR, "_run", lambda argv, **k: subprocess.CompletedProcess(argv, 1, "", "") if argv[0] == "gh" else real(argv, **k))
    assert BR.discover("99zzzzzzzz", home=tmp_path) is None
