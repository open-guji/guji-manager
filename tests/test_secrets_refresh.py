"""secrets_age.refresh_env / refresh_note：取不到时原因可分辨；note 里不带值。"""
import pytest

from guji_manager.jobs import secrets_age as SA


@pytest.fixture(autouse=True)
def _refresh_on(monkeypatch):
    monkeypatch.setenv("GUJI_SECRETS_REFRESH", "1")     # 缺省关（12-24），这些测试测打开后的行为


def test_classify():
    assert "没网" in SA._classify_git_err("fatal: unable to access 'x': Could not resolve host")
    assert "没权限" in SA._classify_git_err("remote: Repository not found.")
    assert "main" in SA._classify_git_err("fatal: couldn't find remote ref main")
    assert "不明" in SA._classify_git_err("???")


def test_no_repo(monkeypatch):
    monkeypatch.setattr(SA, "find_repo", lambda: None)
    monkeypatch.delenv("GUJI_OWNER_IDS", raising=False)
    r = SA.refresh_env()
    assert not r["ok"] and not r["owner"] and "没有密钥仓" in r["why"]
    assert "名单无" in SA.refresh_note(r)


def test_note_has_no_value(monkeypatch):
    monkeypatch.setenv("GUJI_OWNER_IDS", "SECRETVALUE")
    n = SA.refresh_note({"ok": True, "sha": "abc1234", "owner": True, "why": ""})
    assert n == "密钥abc1234 名单有" and "SECRETVALUE" not in n


def test_throttled_and_dispatch_path(monkeypatch, tmp_path):
    """派单路径：cli._secrets_line 打一行、写单子事件；10 分钟内第二次不再 fetch。"""
    import sys
    from guji_manager.jobs import cli
    monkeypatch.setattr(SA, "_STAMP", tmp_path / "st.json")
    calls = []

    def fake(repo=None, fetch=True):
        calls.append(fetch)
        return {"ok": True, "sha": "abc1234", "owner": False, "why": ""}
    monkeypatch.setattr(SA, "refresh_env", fake)
    ev = []

    class _DB:
        def __call__(self, fn, *a, **k):
            ev.append((a, k))
    monkeypatch.setattr(cli.S, "DB", lambda: _DB())
    monkeypatch.setattr(cli.S, "who", lambda: "m1")
    cli._secrets_line(77)
    cli._secrets_line(77)
    assert calls == [True, False]                 # 第二次 10 分钟内：不 fetch
    assert ev and ev[0][0][0] == 77 and "名单无" in ev[0][0][3] and ev[0][1]["level"] == "warn"


def test_default_off_does_nothing(monkeypatch):
    """缺省关：不找仓、不 fetch、不导环境；note 说明关着。"""
    monkeypatch.delenv("GUJI_SECRETS_REFRESH", raising=False)
    monkeypatch.setattr(SA, "find_repo", lambda: (_ for _ in ()).throw(AssertionError("不该找仓")))
    r = SA.refresh_env()
    assert r["ok"] and r["off"]
    assert "关" in SA.refresh_note(r)
