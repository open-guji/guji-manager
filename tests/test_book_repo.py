# -*- coding: utf-8 -*-
"""书仓取法（跑批准备与 bench 共用，2026-11-29 漢書 #18431 缺仓、史記 #18425 停旧）。"""
from __future__ import annotations

import subprocess as sp

import pytest

from guji_manager.jobs import book_repo as BR
from guji_manager.jobs import runner as R


def _git(*a, cwd):
    sp.run(["git", *a], cwd=cwd, check=True, capture_output=True)


def _upstream(d):
    d.mkdir(parents=True)
    (d / "workspace.yaml").write_text("id: x\n", encoding="utf-8")
    _git("init", "-q", "-b", "main", cwd=d)
    _git("add", ".", cwd=d)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "i", cwd=d)
    return d


def _commit(up, name):
    (up / name).write_text("1", encoding="utf-8")
    _git("add", ".", cwd=up)
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", name, cwd=up)


@pytest.fixture
def up(tmp_path, monkeypatch):
    u = _upstream(tmp_path / "upstream")
    monkeypatch.setattr(BR, "url_of", lambda repo: f"file://{u}")     # 本地仓冒充 GitHub
    monkeypatch.setattr(BR, "remote_main", lambda url: None)           # 不问网络
    return u


def test_kind_of_tells_auth_from_net():
    assert BR.kind_of("fatal: could not read Username for 'https://github.com': terminal prompts disabled") == "auth"
    assert BR.kind_of("remote: Repository not found.") == "auth"
    assert BR.kind_of("fatal: unable to access …: Could not resolve host: github.com") == "net"


def test_ensure_clones_when_missing(up, tmp_path):
    d, how = BR.ensure("guji-workspace/zz-book", tmp_path / "home" / "zz-book")
    assert how == "cloned" and (d / "workspace.yaml").exists()
    assert (d / ".git" / "shallow").exists()                           # 浅克隆


def test_ensure_updates_stale_tracking_ref(up, tmp_path):
    """已有书仓没配跟踪规则（`fetch origin main` 不动 origin/main）：显式引用照样取到新提交（#18425）。"""
    d, _ = BR.ensure("guji-workspace/zz-book", tmp_path / "zz-book")
    _git("config", "--unset-all", "remote.origin.fetch", cwd=d)
    _commit(up, "k28.json")
    want = sp.run(["git", "rev-parse", "HEAD"], cwd=up, capture_output=True, text=True).stdout.strip()
    d2, how = BR.ensure("guji-workspace/zz-book", d)
    assert how == "fetched"
    got = sp.run(["git", "rev-parse", "refs/remotes/origin/main"], cwd=d2, capture_output=True, text=True).stdout.strip()
    assert got == want


def test_ensure_reports_stale_against_remote(up, tmp_path, monkeypatch):
    d, _ = BR.ensure("guji-workspace/zz-book", tmp_path / "zz-book")
    _git("remote", "set-url", "origin", "https://example.invalid/zz", cwd=d)
    monkeypatch.setattr(BR, "fetch_main", lambda d: "a" * 40)          # fetch「成功」却还是旧的
    monkeypatch.setattr(BR, "remote_main", lambda url: "f" * 40)
    with pytest.raises(BR.RepoError, match="落后远端 main") as e:
        BR.ensure("guji-workspace/zz-book", d)
    assert e.value.kind == "stale"


def test_ensure_clone_without_credentials_says_so(tmp_path, monkeypatch):
    def run(argv, *a, **k):
        return sp.CompletedProcess(argv, 128, "", "fatal: could not read Username for 'https://github.com': "
                                                  "terminal prompts disabled")
    monkeypatch.setattr(BR, "_run", run)
    with pytest.raises(BR.RepoError, match="缺凭据") as e:
        BR.ensure("guji-workspace/zz-book", tmp_path / "zz-book")
    assert e.value.kind == "auth" and not (tmp_path / "zz-book").exists()


def _job(tmp_path, spec):
    j = object.__new__(R.Job)
    j.spec, j.dry, j.ws, j.prep_override = spec, False, None, {}
    j.id, j.aid, j.dir = 1, 1, tmp_path
    j.evs = []
    j.ev = lambda msg, **k: j.evs.append(msg)
    return j


def test_prep_fetches_book_repo_before_script_and_stops_on_auth(tmp_path, monkeypatch):
    """准备先取书仓：读不了私有仓就停在「取书仓」、写明缺凭据，不交给准备脚本退回旧总仓（漢書 #18431）。"""
    monkeypatch.setattr(R.Path, "home", classmethod(lambda cls: tmp_path))
    j = _job(tmp_path, {"ws_glob": "988g89tszv-*"})
    monkeypatch.setattr(BR, "ensure", lambda repo: (_ for _ in ()).throw(BR.RepoError("auth", "克隆书仓 x 失败，缺凭据：…")))
    with pytest.raises(R.StageError, match="取书仓.*缺凭据") as e:
        j.ensure_book_repo("guji-workspace/988g89tszv-han-shu-wen-yuan-ge")
    assert e.value.env is False                                         # 换会话重试也一样，等人定
    # 本机即使有旧总仓目录也不再退回：老总仓 2026-12-05 下线
    (tmp_path / "guji-workspace" / "988g89tszv-han-shu").mkdir(parents=True)
    with pytest.raises(R.StageError, match="取书仓.*缺凭据"):
        j.ensure_book_repo("guji-workspace/988g89tszv-han-shu-wen-yuan-ge")
    # 网络类：换会话重试
    monkeypatch.setattr(BR, "ensure", lambda repo: (_ for _ in ()).throw(BR.RepoError("stale", "落后远端 main")))
    with pytest.raises(R.StageError) as e:
        j.ensure_book_repo("guji-workspace/988g89tszv-han-shu-wen-yuan-ge")
    assert e.value.env is True


def test_check_fresh_asks_session_git_proxy_too(up, tmp_path, monkeypatch):
    """云会话执行方的 origin 是会话 git 代理（http://…@127.0.0.1/git/…），也要问远端（11-29 #18436 只认 https 时被跳过）。"""
    d, _ = BR.ensure("guji-workspace/zz-book", tmp_path / "zz-book")
    _git("remote", "set-url", "origin", "http://local_proxy@127.0.0.1:9/git/guji-workspace/zz-book", cwd=d)
    asked = []
    monkeypatch.setattr(BR, "remote_main", lambda url: asked.append(url) or "f" * 40)
    with pytest.raises(BR.RepoError, match="落后远端 main"):
        BR.check_fresh(d, "a" * 40)
    assert asked and asked[0].startswith("http://local_proxy@")


def test_clear_stale_locks_removes_old_lock_when_no_git(tmp_path, monkeypatch):
    import os, time
    g = tmp_path / ".git"
    g.mkdir()
    old, new = g / "shallow.lock", g / "index.lock"
    old.write_text(""); new.write_text("")
    t = time.time() - 3600
    os.utime(old, (t, t))
    monkeypatch.setattr(BR, "_git_busy", lambda d: False)
    assert BR.clear_stale_locks(tmp_path) == ["shallow.lock"]
    assert not old.exists() and new.exists()          # 太新的锁不动


def test_clear_stale_locks_keeps_lock_when_git_busy(tmp_path, monkeypatch):
    import os, time
    g = tmp_path / ".git"
    g.mkdir()
    lk = g / "shallow.lock"
    lk.write_text("")
    os.utime(lk, (time.time() - 3600,) * 2)
    monkeypatch.setattr(BR, "_git_busy", lambda d: True)
    assert BR.clear_stale_locks(tmp_path) == [] and lk.exists()


def test_stale_error_carries_raw_fetch_output(up, tmp_path, monkeypatch):
    """EXE1 12-24 #31888：stale 判定时要带最近一次 git fetch 的原始输出（遮掉远端地址里的凭据）。"""
    d, _ = BR.ensure("guji-workspace/zz-book", tmp_path / "zz-book")
    BR.LAST_FETCH[0] = ""
    monkeypatch.setattr(BR, "remote_main", lambda url: "f" * 40)
    monkeypatch.setattr(BR, "STALE_WAIT_S", 0)
    BR.fetch_main(d)
    assert "git fetch" in BR.LAST_FETCH[0] and "退出码 0" in BR.LAST_FETCH[0]
    _git("remote", "set-url", "origin", "https://example.invalid/zz", cwd=d)
    monkeypatch.setattr(BR, "fetch_main", lambda d_: "a" * 40)
    BR.LAST_FETCH[0] = "git fetch -q origin → 退出码 0，输出：remote: http://tok:s3cr3t@x/y"
    with pytest.raises(BR.RepoError) as e:
        BR.ensure("guji-workspace/zz-book", d)
    assert "最近一次 git fetch" in str(e.value)
