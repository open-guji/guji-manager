import json
import os
import subprocess

from guji_manager import ver_report as V


def test_info_never_raises_and_has_no_path_or_user(monkeypatch):
    V._CACHE = None
    monkeypatch.setattr(V, "_from_git", lambda root: (_ for _ in ()).throw(OSError("boom")))
    out = V.safe_info()
    assert out["src"] == "未知" and out["is_tag"] is False          # 失败只记日志，返回未知（算未自报）
    V._CACHE = None
    i = V.info("db push", False)
    blob = json.dumps(i, ensure_ascii=False)
    assert os.path.expanduser("~") not in blob and "@" not in blob and i["cmd"] == "db push" and i["dry"] is False


def test_git_checkout_tag_and_dirty(tmp_path):
    r = str(tmp_path)
    run = lambda *a: subprocess.run(["git", "-C", r, *a], check=True, capture_output=True)   # noqa: E731
    run("init", "-q")
    run("config", "user.email", "x@x"); run("config", "user.name", "x")
    (tmp_path / "f.txt").write_text("a")
    run("add", "."); run("commit", "-qm", "m"); run("tag", "v1.2.3")
    i = V._from_git(r)
    assert i["is_tag"] and i["tag"] == "v1.2.3" and i["dirty"] is False
    (tmp_path / "f.txt").write_text("b")
    assert V._from_git(r)["dirty"] is True                           # 只记有无，不带文件名
    run("commit", "-qam", "m2")
    i = V._from_git(r)
    assert not i["is_tag"] and i["tag"] is None                       # 提交已离开 tag


def test_no_git_dir_means_none(tmp_path):
    assert V._from_git(str(tmp_path)) is None


def test_dist_direct_url(monkeypatch):
    class D:
        version = "0.8.205"

        def read_text(self, n):
            return json.dumps({"url": "https://user:tok@github.com/open-guji/guji-manager", "vcs_info": {"vcs": "git", "commit_id": "abcdef0123456789", "requested_revision": "v0.8.205"}})
    import importlib.metadata as md
    monkeypatch.setattr(md, "distribution", lambda n: D())
    i = V._from_dist()
    assert i["is_tag"] and i["tag"] == "v0.8.205" and i["commit"] == "abcdef0123"
    assert "tok" not in json.dumps(i)                                # url 里的用户名、令牌不带


def test_command_name_whitelist():
    tab = ({"land-web", "db", "decision"}, {"db": {"push", "pull"}})
    assert V.command_name(["land-web", "hanshu", "--apply"], tab) == "land-web"       # 参数值不记
    assert V.command_name(["db", "push", "x"], tab) == "db push"
    assert V.command_name(["db", "foo"], tab) == "db"                                  # 没有这个子命令只记第一个词
    assert V.command_name(["rm", "-rf", "/home/someone"], tab) == "?"                  # 不是顶层命令记「?」
    assert V.command_name([], tab) == "?"


def test_command_table_real_registry_has_db_push():
    tops, subs = V._command_table()
    assert "land-web" in tops and "db" in tops and {"push", "pull"} <= subs.get("db", set())
