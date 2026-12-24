"""secrets_age.refresh_env / refresh_note：取不到时原因可分辨；note 里不带值。"""
from guji_manager.jobs import secrets_age as SA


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
