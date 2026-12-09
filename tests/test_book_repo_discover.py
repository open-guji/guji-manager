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


def test_discover_two_local_repos_raises_with_candidates(tmp_path, monkeypatch):
    _mk(tmp_path, "99zzzzzzzz-a", "https://github.com/guji-workspace/99zzzzzzzz-a")
    _mk(tmp_path, "99zzzzzzzz-b", "git@github.com:guji-workspace/99zzzzzzzz-b.git")
    real = BR._run

    def run(argv, **k):
        assert argv[0] != "gh", "不该走到 gh 搜索"
        return real(argv, **k)
    monkeypatch.setattr(BR, "_run", run)
    try:
        BR.discover("99zzzzzzzz", home=tmp_path)
    except BR.AmbiguousRepo as e:
        assert e.names == ["guji-workspace/99zzzzzzzz-a", "guji-workspace/99zzzzzzzz-b"]
    else:
        raise AssertionError("应抛 AmbiguousRepo")


def test_discover_gh_missing_returns_none(tmp_path, monkeypatch):
    """gh 不在 PATH：subprocess.run 抛 FileNotFoundError，discover 当没找到，不崩。"""
    def boom(*a, **k):
        raise FileNotFoundError("gh")
    monkeypatch.setattr(BR.subprocess, "run", boom)
    assert BR.discover("99zzzzzzzz", home=tmp_path) is None
    assert BR._run(["gh", "x"]).returncode == 127


def test_discover_gh_multiple_raises(tmp_path, monkeypatch):
    out = "99zzzzzzzz-a\n99zzzzzzzz-b\nother\n"
    monkeypatch.setattr(BR, "_run", lambda argv, **k: subprocess.CompletedProcess(argv, 0, out, ""))
    try:
        BR.discover("99zzzzzzzz", home=tmp_path)
    except BR.AmbiguousRepo as e:
        assert e.names == ["guji-workspace/99zzzzzzzz-a", "guji-workspace/99zzzzzzzz-b"]
    else:
        raise AssertionError("应抛 AmbiguousRepo")


def test_discover_ignores_other_org(tmp_path, monkeypatch):
    _mk(tmp_path, "99zzzzzzzz-x", "https://github.com/someone/99zzzzzzzz-x")
    real = BR._run
    monkeypatch.setattr(BR, "_run", lambda argv, **k: subprocess.CompletedProcess(argv, 1, "", "") if argv[0] == "gh" else real(argv, **k))
    assert BR.discover("99zzzzzzzz", home=tmp_path) is None


def test_ws_repo_of_table_then_discover(tmp_path, monkeypatch):
    """统一入口：登记表优先；没登记且 discover=True 才按书仓 origin 找（job submit／bench 共用）。"""
    from guji_manager.jobs import spec as SP
    assert SP.ws_repo_of("96mid1ogzk") == SP.WS_REPOS["96mid1ogzk"]
    assert SP.ws_repo_of("siku-zongmu") == SP.WS_REPOS["96mid1ogzk"]      # 短工作区 id 先换书 ID
    monkeypatch.setattr(BR, "discover", lambda b, home=None: f"guji-workspace/{b}-x")
    assert SP.ws_repo_of("99zzzzzzzz") is None
    assert SP.ws_repo_of("99zzzzzzzz", discover=True) == "guji-workspace/99zzzzzzzz-x"
