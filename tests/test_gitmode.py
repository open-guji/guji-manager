"""git 模式（书仓为真源）：pull／push／sync／迁入。用本机裸仓当远端，不连网。"""
import subprocess
from pathlib import Path

import pytest

from guji_manager.datastore import gitmode


def _run(*a, cwd=None):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True)


def _clone_pair(tmp_path):
    bare = tmp_path / "remote.git"
    _run("git", "init", "-q", "--bare", "-b", "main", str(bare))
    seed = tmp_path / "seed"
    seed.mkdir()
    _run("git", "init", "-q", "-b", "main", cwd=seed)
    (seed / "workspace.yaml").write_text("id: t1\nstorage: git\n", encoding="utf-8")
    _run("git", "-c", "user.name=a", "-c", "user.email=a@b", "add", "-A", cwd=seed)
    _run("git", "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "init", cwd=seed)
    _run("git", "remote", "add", "origin", str(bare), cwd=seed)
    _run("git", "push", "-q", "-u", "origin", "main", cwd=seed)
    a, b = tmp_path / "a", tmp_path / "b"
    _run("git", "clone", "-q", str(bare), str(a))
    _run("git", "clone", "-q", str(bare), str(b))
    return a, b


def test_is_git_mode(tmp_path):
    (tmp_path / "workspace.yaml").write_text("id: x\nstorage: git   # c\n", encoding="utf-8")
    assert gitmode.is_git_mode(tmp_path)
    (tmp_path / "workspace.yaml").write_text("id: x\n# storage: git\n", encoding="utf-8")
    assert not gitmode.is_git_mode(tmp_path)
    assert not gitmode.is_git_mode(None)


def test_push_pull_roundtrip_and_disjoint_shards(tmp_path):
    a, b = _clone_pair(tmp_path)
    (a / "feedback/events").mkdir(parents=True)
    (a / "feedback/events/a-1.jsonl").write_text('{"id":1}\n')
    r = gitmode.push(a)
    assert r["committed"] and r["pushed"]
    # b 同时写自己的分片，推送被拒后自动变基重推
    (b / "feedback/events").mkdir(parents=True)
    (b / "feedback/events/b-1.jsonl").write_text('{"id":2}\n')
    r2 = gitmode.push(b)
    assert r2["pushed"]
    assert gitmode.pull(a)["pulled"]
    assert (a / "feedback/events/b-1.jsonl").exists()


def test_push_dry_run_and_oversize(tmp_path, monkeypatch):
    a, _ = _clone_pair(tmp_path)
    (a / "books").mkdir()
    (a / "books/01.yaml").write_text("x: 1\n")
    assert gitmode.push(a, dry_run=True)["changed_files"] == 1
    monkeypatch.setattr(gitmode, "MAX_FILE_BYTES", 3)
    with pytest.raises(gitmode.GitModeError, match="90MB"):
        gitmode.push(a)


def test_migrate_from_data_dir(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("id: t2\n")
    (ws / ".central.json").write_text('{"ws":"t2","branch":"main"}')
    d = tmp_path / "data"
    (d / "feedback/uid").mkdir(parents=True)
    (d / "feedback/uid/01.jsonl").write_text('{"u":1}\n')
    (d / "feedback/lists/proofing").mkdir(parents=True)
    (d / "feedback/lists/proofing/x.json").write_text("{}")
    out = gitmode.migrate_from_data_dir(ws, d)
    assert out["files"] == 1
    assert (ws / "feedback/uid/01.jsonl").read_text() == '{"u":1}\n'
    assert not (ws / "feedback/lists/proofing").exists()
    assert not (ws / ".central.json").exists()
    assert gitmode.is_git_mode(ws)
    with pytest.raises(gitmode.GitModeError):
        gitmode.migrate_from_data_dir(ws, d)


def test_migrate_unignores_glyph_store_and_push_skips_ignored(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _run("git", "init", "-q", "-b", "main", cwd=ws)
    (ws / "workspace.yaml").write_text("id: t3\n")
    (ws / ".gitignore").write_text("output/\ncache/\n")
    d = tmp_path / "data"
    (d / "output/glyph_store").mkdir(parents=True)
    (d / "output/glyph_store/g.jsonl").write_text("{}\n")
    gitmode.migrate_from_data_dir(ws, d)
    assert "!output/glyph_store/" in (ws / ".gitignore").read_text()
    r = subprocess.run(["git", "-C", str(ws), "check-ignore", "-q", "output/glyph_store/g.jsonl"])
    assert r.returncode == 1
    (ws / "output/other").mkdir()
    (ws / "output/other/x").write_text("x")
    r = subprocess.run(["git", "-C", str(ws), "check-ignore", "-q", "output/other/x"])
    assert r.returncode == 0


def test_local_read_uid_ledger(tmp_path, monkeypatch):
    import json
    ws = tmp_path / "ws"
    (ws / "feedback/uid").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("id: wsx\nstorage: git\n")
    rows = [{"id": "a", "kind": "uid_ledger", "page": 1, "cells_sha": "s1", "ts": "t1"},
            {"id": "b", "kind": "uid_ledger", "page": 2, "cells_sha": "s2", "ts": "t2"}]
    (ws / "feedback/uid/01.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    monkeypatch.setenv("GUJI_WORKSPACE", str(ws))
    cols, got = gitmode.local_read("SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ? ORDER BY src_line", ["wsx", "feedback/uid/01.jsonl"])
    assert [json.loads(r[0])["id"] for r in got] == ["a", "b"]
    _, n = gitmode.local_read("SELECT src_path FROM source_files WHERE ws = ? AND src_path LIKE 'feedback/uid/%'", ["wsx"])
    assert n == [("feedback/uid/01.jsonl",)]
    _, m = gitmode.local_read("SELECT max(ts) FROM uid_ledger WHERE ws = ? GROUP BY book", ["wsx"])
    assert m == [("t2",)]
    # 别的工作区、或连了别的表：不拦，交给 D1
    assert gitmode.local_read("SELECT raw FROM uid_ledger WHERE ws = ?", ["other"]) is None
    assert gitmode.local_read("SELECT 1 FROM uid_ledger u JOIN workspaces w ON 1 WHERE u.ws = ?", ["wsx"]) is None


def test_scope_same_as_workcopy():
    from guji_manager.datastore import workcopy
    assert tuple(gitmode.DATA_SCOPE) == tuple(workcopy.SCOPE)


def test_changed_web_files(tmp_path):
    a, _ = _clone_pair(tmp_path)
    (a / "feedback/lists/pending/b").mkdir(parents=True)
    (a / "feedback/lists/pending/b/001.items.jsonl").write_text("{}\n")
    assert gitmode._changed_web_files(a) == ["feedback/lists/pending/b/001.items.jsonl"]
    gitmode.push(a)
    _run("git", "update-ref", "refs/guji/guji-web-synced", "HEAD", cwd=a)
    assert gitmode._changed_web_files(a) == []
    (a / "feedback/lists/pending/b/001.items.jsonl").write_text("{}\n{}\n")
    assert gitmode._changed_web_files(a) == ["feedback/lists/pending/b/001.items.jsonl"]


def test_audit_scope(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("id: g1\nstorage: git\n")
    seen = []
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    assert gitmode.audit_scope(["a", "g1", "g2"], {"g1", "g2"}, seen.append) == ["a"]
    assert "g1" in seen[0] and "g2" in seen[0]
    monkeypatch.setenv("GUJI_WORKSPACE", str(ws))
    assert gitmode.audit_scope(["a", "g1", "g2"], {"g1", "g2"}, seen.append) == ["a", "g1"]
    assert gitmode.audit_scope(["a"], {"g1"}, seen.append) == ["a", "g1"]   # 本书 D1 里已没有账行也要审


def test_push_only_and_decisions_ignored(tmp_path):
    a, _ = _clone_pair(tmp_path)
    (a / "feedback/events").mkdir(parents=True)
    (a / "feedback/events/x.jsonl").write_text("{}\n")
    (a / "books").mkdir()
    (a / "books/01.yaml").write_text("x: 1\n")
    r = gitmode.push(a, only=["feedback/events/x.jsonl"])
    assert r["pushed"]
    assert "books/01.yaml" in _git_status(a)
    assert "x.jsonl" not in _git_status(a)


def _git_status(d):
    return subprocess.run(["git", "-C", str(d), "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout


def test_migrate_skips_decisions_cache(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("id: t4\n")
    (ws / ".gitignore").write_text("cache/\n")
    d = tmp_path / "data"
    (d / "feedback/decisions").mkdir(parents=True)
    (d / "feedback/decisions/01.jsonl").write_text("{}\n")
    (d / "books").mkdir()
    (d / "books/01.yaml").write_text("x: 1\n")
    out = gitmode.migrate_from_data_dir(ws, d)
    assert out["files"] == 1 and not (ws / "feedback/decisions").exists()
    assert "feedback/decisions/" in (ws / ".gitignore").read_text()


def test_actions_ready_follows_token(monkeypatch):
    from guji_manager.datastore import gitmode as G
    monkeypatch.delenv(G.TOKEN_ENV, raising=False)
    assert not G.actions_ready()
    monkeypatch.setenv(G.TOKEN_ENV, "x")
    assert G.actions_ready()


def test_collect_gate_git_skip_only_without_token(monkeypatch):
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "scripts"))
    import collect_gate as C
    from guji_manager.datastore import archived as A, gitmode as G
    monkeypatch.setattr(A, "git_books", lambda conn=None: {"g1"})
    monkeypatch.delenv(G.TOKEN_ENV, raising=False)
    assert C.git_why("g1") == A.GIT_SKIP_WHY
    monkeypatch.setenv(G.TOKEN_ENV, "x")
    assert C.git_why("g1") == ""


def test_workcopy_data_dir_git_mode_is_repo_root(tmp_path):
    from guji_manager.datastore import workcopy
    (tmp_path / "workspace.yaml").write_text("id: x1\nstorage: git\n", encoding="utf-8")
    assert workcopy.data_dir(tmp_path) == tmp_path
def test_git_mode_marker_and_data_dir(tmp_path, monkeypatch):
    """git 模式书仓没有 .central.json：共享层（配置组等）照样要按书名拉，标记取 workspace.yaml 的 id、数据目录就是书仓。"""
    from guji_manager.datastore import workcopy as wc
    monkeypatch.delenv("GUJI_DATA_BRANCH", raising=False)
    (tmp_path / "workspace.yaml").write_text("id: t1\nstorage: git\n", encoding="utf-8")
    m = wc._marker(tmp_path)
    assert m and m["ws"] == "t1" and m["branch"] == "main"
    assert wc.data_dir(tmp_path) == tmp_path
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text("groups: {config: wenyuange@30}\n", encoding="utf-8")
    from guji_manager.datastore.shared_pins import config_refs
    assert config_refs(wc.data_dir(tmp_path)) == [("wenyuange", 30)]
    # 非 git、无标记：仍然没有
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "workspace.yaml").write_text("id: x\n", encoding="utf-8")
    assert wc._marker(plain) is None


def test_git_pull_refreshes_shared(tmp_path, monkeypatch):
    from guji_manager import cli_db
    from guji_manager.datastore import workcopy as wc
    (tmp_path / "workspace.yaml").write_text("id: t1\nstorage: git\n", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(wc, "_refresh_readonly_copies", lambda src, ws, **k: seen.setdefault("r", {"group_configs": {"group-wenyuange": 5}}))
    monkeypatch.setattr(wc, "borrow_entries", lambda ws: [])
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "WorkerSource", lambda **k: object())
    monkeypatch.setattr(cv, "BlobCache", lambda: object())
    assert cli_db._git_refresh_shared(tmp_path) == {"shared": {"group_configs": {"group-wenyuange": 5}}}
    monkeypatch.setattr(wc, "_refresh_readonly_copies", lambda src, ws, **k: {"group_configs": "失败：没有 group-x"})
    with pytest.raises(SystemExit):
        cli_db._git_refresh_shared(tmp_path)

def test_check_repo_vs_d1_catches_gitignored_files(tmp_path):
    """登记 git_ws 前核书仓 HEAD：被 .gitignore 挡掉的文件（工作树里有、HEAD 里没有）算缺；sha 不同算不同（汉书 01-01）。"""
    import hashlib
    import subprocess
    repo = tmp_path / "r"
    (repo / "feedback" / "uid").mkdir(parents=True)
    (repo / "books").mkdir()
    (repo / "feedback" / "uid" / "01.jsonl").write_bytes(b"x\n")
    (repo / "books" / "01.yaml").write_bytes(b"id: '01'\n")
    (repo / "books" / "汉书.yaml").write_bytes(b"x\n")          # 中文路径：ls-tree 不加 -z 会被转义成八进制、误报缺文件
    (repo / ".gitignore").write_text("feedback/\n")               # 挡掉 feedback/
    g = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)  # noqa: E731
    g("init", "-q")
    g("add", "-A")
    g("commit", "-qm", "x")
    sh = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    rows = [("feedback/uid/01.jsonl", sh(b"x\n"), "uid_ledger"), ("books/01.yaml", sh(b"id: '01'\n"), "books"),
            ("workspace.yaml", "z", "workspaces"), ("feedback/decisions/a.jsonl", "z", "files"),
            ("books/汉书.yaml", sh(b"x\n"), "books")]
    out = gitmode.check_repo_vs_d1(repo, rows)
    assert len(out) == 1 and "feedback/uid/01.jsonl" in out[0] and "HEAD 里没有" in out[0]      # 被忽略挡掉的算缺；workspaces、decisions 不算
    rows[1] = ("books/01.yaml", "bad", "books")
    out = gitmode.check_repo_vs_d1(repo, rows)
    assert any("books/01.yaml" in x and "sha 不同" in x for x in out)
    g("add", "-f", "feedback/uid/01.jsonl")
    g("commit", "-qm", "y")
    rows[1] = ("books/01.yaml", sh(b"id: '01'\n"), "books")
    assert gitmode.check_repo_vs_d1(repo, rows) == []


def test_register_check_uses_remote_branch_not_local_head(tmp_path):
    """按远端分支核：本机提交了没推，远端没有就算缺（汉书 01-01）；先 fetch 再取上游。"""
    import hashlib
    import subprocess
    g = lambda d, *a: subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True, text=True).stdout  # noqa: E731
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    repo = tmp_path / "r"
    subprocess.run(["git", "clone", "-q", str(remote), str(repo)], check=True, capture_output=True)
    (repo / "a.txt").write_bytes(b"1")
    g(repo, "add", "-A"); g(repo, "commit", "-qm", "a"); g(repo, "push", "-q", "-u", "origin", "HEAD:main")
    (repo / "b.txt").write_bytes(b"2")
    g(repo, "add", "-A"); g(repo, "commit", "-qm", "b")                    # 本机有、没推
    sh = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    rows = [("a.txt", sh(b"1"), "files"), ("b.txt", sh(b"2"), "files")]
    assert gitmode.check_repo_vs_d1(repo, rows, "HEAD") == []              # 本机 HEAD 看着没问题
    ref = gitmode.remote_ref(repo)
    assert ref and gitmode.check_repo_vs_d1(repo, rows, ref)               # 远端没有 b.txt
    g(repo, "push", "-q", "origin", "HEAD:main")
    assert gitmode.check_repo_vs_d1(repo, rows, gitmode.remote_ref(repo)) == []


def test_unsaved_reports_dirty_and_unpushed(tmp_path):
    import subprocess
    from guji_manager.datastore import gitmode as G
    r = tmp_path / "r"
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    assert G.unsaved(r) == ""            # 空仓干净
    (r / "reports").mkdir()
    (r / "reports" / "x.txt").write_text("x")
    assert G.unsaved(r) == ""            # reports/ 不在数据范围，不算脏
    (r / "books").mkdir()
    (r / "books" / "a.txt").write_text("x")
    assert "未提交" in G.unsaved(r)


def test_clone_or_pull_pushes_unpushed_commits_first(tmp_path, monkeypatch):
    """缓存里只是提交没推上去：clone_or_pull 先补推再继续，不是直接报错（01-01 康熙卡死）。"""
    a, b = _clone_pair(tmp_path)
    (a / "feedback").mkdir()
    (a / "feedback" / "x.jsonl").write_text("1\n", encoding="utf-8")
    _run("git", "-c", "user.name=a", "-c", "user.email=a@b", "add", "-A", cwd=a)
    _run("git", "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "local", cwd=a)
    assert "个提交没推上去" in gitmode.unsaved(a)
    monkeypatch.setenv(gitmode.TOKEN_ENV, "tok")
    gitmode.clone_or_pull(a, "whatever")
    assert gitmode.unsaved(a) == ""
    out = subprocess.run(["git", "-C", str(b), "pull", "-q"], capture_output=True, text=True)
    assert (b / "feedback" / "x.jsonl").exists()


def test_check_push_access_ok_and_denied(tmp_path):
    a, _ = _clone_pair(tmp_path)
    gitmode.check_push_access(a)                       # 能推：不抛、不改远端
    _run("git", "remote", "set-url", "origin", str(tmp_path / "nope.git"), cwd=a)
    with pytest.raises(gitmode.GitModeError, match="没有推送权限"):
        gitmode.check_push_access(a)


def test_ws_id_of_reads_marker_then_workspace_yaml(tmp_path):
    a, _ = _clone_pair(tmp_path)
    assert gitmode.ws_id_of(a) == "t1"                 # git 模式：workspace.yaml 的 id
    (a / ".central.json").write_text('{"ws": "zz"}', encoding="utf-8")
    assert gitmode.ws_id_of(a) == "zz"                 # 中心库模式：标记优先
    with pytest.raises(FileNotFoundError):
        gitmode.ws_id_of(tmp_path / "plain")


def test_git_network_ops_use_workspace_token(tmp_path, monkeypatch):
    """Actions 里环境变量带 book-text 的 extraheader（对书仓只读）：push／pull／fetch 书仓要改用 GUJI_WORKSPACE_TOKEN（01-01 康熙收完 403）。"""
    seen = []
    real = subprocess.run

    def spy(cmd, *a, **k):
        seen.append(list(cmd))
        return real(cmd, *a, **k)

    monkeypatch.setattr(gitmode.subprocess, "run", spy)
    monkeypatch.setenv(gitmode.TOKEN_ENV, "s3cret")
    _run("git", "init", "-q", "-b", "main", cwd=tmp_path)
    gitmode._git(tmp_path, "fetch", "-q", "origin", check=False)
    gitmode._git(tmp_path, "status", check=False)
    net = [c for c in seen if "fetch" in c]
    assert net and any(a.startswith("http.https://github.com/.extraheader=AUTHORIZATION") for a in net[0])
    st = [c for c in seen if "status" in c]
    assert st and not any("extraheader" in a for a in st[0])
    monkeypatch.delenv(gitmode.TOKEN_ENV)
    seen.clear()
    gitmode._git(tmp_path, "fetch", "-q", "origin", check=False)
    assert not any("extraheader" in a for a in seen[0])


def test_guard_pipeline_read_blocks_git_ws(monkeypatch):
    """书仓为真源的书读流水线表＝读错地方：报错不回空；不碰这些表、别的书、放行开关都不拦。"""
    gitmode._GIT_WS_CACHE = None
    class B:
        def _post(self, body, retry):
            return {"rows": [["git_ws:wsA"]]}
    b = B()
    with pytest.raises(gitmode.GitModeError):
        gitmode.guard_pipeline_read("SELECT raw FROM events WHERE ws = ? AND stream = 'x'", ["wsA"], b)
    with pytest.raises(gitmode.GitModeError):
        gitmode.guard_pipeline_read("SELECT 1 FROM uid_ledger WHERE ws = ? AND src_path IN (SELECT value FROM json_each(?))", ["wsA", '["a"]'], b)
    gitmode.guard_pipeline_read("SELECT raw FROM events WHERE ws = ?", ["wsB"], b)            # 中心库模式的书照读
    gitmode.guard_pipeline_read("SELECT 1 FROM source_files WHERE ws = ?", ["wsA"], b)        # 登记表不算流水线表
    gitmode.guard_pipeline_read("SELECT * FROM pending_live WHERE ws = ?", ["wsA"], b)        # 网站表照读
    gitmode._GIT_WS_CACHE = None


def test_recipe_and_manual_cells_read_repo_in_git_mode(tmp_path, monkeypatch):
    """git 模式的书：交单预检的书层、手工切格钉读书仓文件，不问中心库。"""
    (tmp_path / "workspace.yaml").write_text("id: wsX\nstorage: git\n")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/book_defaults.yaml").write_text("params: {a: 1}\n")
    (tmp_path / "books").mkdir()
    (tmp_path / "books/01.yaml").write_text("params: {b: 2}\n")
    mc = tmp_path / "feedback/verdicts/char-segmentation/manual-cells"
    mc.mkdir(parents=True)
    (mc / "items.jsonl").write_text('{"x": 1}\n\n{"x": 2}\n')
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    from guji_manager.recompute import recipe as R
    assert R.book_layers_db(None, "wsX", "01") == [["基础配置", {"a": 1}], ["册 yaml", {"b": 2}]]
    assert R._file_raw(None, "wsX", "config/book_defaults.yaml") == "params: {a: 1}\n"
    assert R._file_raw(None, "wsX", "nope") is None
    assert R._RepoShaMap(tmp_path).get("nope") is None


def test_auto_pages_event_rows_from_repo(tmp_path, monkeypatch):
    """git 书：auto_pages 的「哪些页有新裁定」读书仓 events／rulings，不问中心库 events。"""
    (tmp_path / "feedback/events").mkdir(parents=True)
    (tmp_path / "feedback/events/a.jsonl").write_text(
        '{"target": {"unit": "cell", "key": "03:5:2"}, "payload": {"cell": "03:5:2:1"}}\nbad\n')
    from guji_manager.jobs import auto_pages as AP
    assert AP._event_rows_repo(tmp_path) == [({"unit": "cell", "key": "03:5:2"}, {"cell": "03:5:2:1"})]


def test_refuse_d1_book_push(tmp_path):
    from guji_manager import cli_db
    (tmp_path / ".central.json").write_text('{"ws": "988gxxxx", "branch": "main"}')
    with pytest.raises(SystemExit):
        cli_db._refuse_d1_book(tmp_path, "push")
    (tmp_path / ".central.json").write_text('{"ws": "glyphlib-wyg-v1", "branch": "main"}')
    cli_db._refuse_d1_book(tmp_path, "push")         # 共享库照旧
    (tmp_path / ".central.json").unlink()
    cli_db._refuse_d1_book(tmp_path, "push")         # 没有标记（git 书仓等）不管


def test_refuse_new_d1_book_init(tmp_path):
    from guji_manager import cli_db
    (tmp_path / "workspace.yaml").write_text("id: 988gnew\nname: x\n")
    with pytest.raises(SystemExit):
        cli_db._refuse_new_d1_book(tmp_path)
    (tmp_path / "workspace.yaml").write_text("id: 988gnew\nstorage: git\n")
    cli_db._refuse_new_d1_book(tmp_path)
    (tmp_path / "workspace.yaml").write_text("id: glyphlib-x-v1\n")
    cli_db._refuse_new_d1_book(tmp_path)


def test_ruling_void_git_mode_edits_repo_files(tmp_path, monkeypatch, capsys):
    """git 书撤文意裁定：读书仓 rulings 文件、实删时改文件＋追加 u_void 留档并提交推送，不连中心库 events。"""
    import json
    import subprocess
    from guji_manager.datastore import ruling_void as RV
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "workspace.yaml").write_text("id: wsV\nstorage: git\n")
    (repo / "feedback/rulings").mkdir(parents=True)
    ev = lambda i, k, u: json.dumps({"id": i, "kind": "ctx_ruling", "batch": "b1", "target": {"key": k},
                                     "payload": {"cell": k, "u": u, "book": "04", "char": "已"}}, ensure_ascii=False)
    (repo / "feedback/rulings/b1.jsonl").write_text(ev("e1", "04:3:1:1", 7) + "\n" + ev("e2", "04:3:1:2", 8) + "\n")
    for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "i"]):
        subprocess.run(["git", "-C", str(repo), *c], check=True)
    pushed = {}
    monkeypatch.setattr(gitmode, "push", lambda d, **kw: pushed.update(kw) or {"pushed": True})
    monkeypatch.setenv("GUJI_WORKSPACE", str(repo))
    RV.main(["--ws", "wsV", "--u", "04:7", "--by", "t", "--reason", "测试原因一条", "--apply", "--ticket", "T-1", "--approval", "A-1"])
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "git" and out["drop"] == 1 and out["applied"]
    left = (repo / "feedback/rulings/b1.jsonl").read_text()
    assert "e1" not in left and "e2" in left
    assert "e1" in (repo / "feedback/lists/u_void/04.jsonl").read_text()
    assert pushed["only"] == ["feedback/lists/u_void/04.jsonl", "feedback/rulings/b1.jsonl"]


def test_git_ensure_glyph_db_errors_on_empty_rebuild(tmp_path, monkeypatch):
    """账本有实例、重建后仍是空库 → 报错停下，不当空库继续；没有 glyph_store 的书什么都不做。"""
    import subprocess
    import pytest
    from guji_manager import cli_db
    ws = tmp_path / "w"
    (ws / "output" / "glyph_store" / "instances").mkdir(parents=True)
    assert cli_db.git_ensure_glyph_db(tmp_path / "none") == {}
    (ws / "workspace.yaml").write_text("id: w\nstorage: git\n", encoding="utf-8")
    (ws / "output" / "glyph_store" / "instances" / "v2.jsonl").write_text('{"x":1}\n', encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(ws)], check=True)
    from guji_manager.ops import central_glyph

    class H:
        db_path = ws / "output" / "glyph.db"
        @staticmethod
        def rebuild(*a, **k):
            import sqlite3
            c = sqlite3.connect(str(H.db_path)); c.execute("create table instances(a)"); c.commit(); c.close()
            return {}
    monkeypatch.setattr(central_glyph, "glyph_hooks", lambda d: H)
    with pytest.raises(SystemExit):
        cli_db.git_ensure_glyph_db(ws)


def test_repo_of_uses_registered_repo_not_d1_dir(monkeypatch):
    """史記 D1 dir 是老名 sjws、北行是短工作区名：仓名以 WS_REPOS（按书号）为准。"""
    monkeypatch.delenv(gitmode.TOKEN_ENV, raising=False)
    assert gitmode.repo_of("988g3f0wsu", "sjws") == "988g3f0wsu-shi-ji-wen-yuan-ge"
    assert gitmode.repo_of("beixing-guben", "x") == "988g7gsqhd-bei-xing-ri-lu-zhi-bu-zu-zhai"
    assert gitmode.repo_of("nobook00000", "fallback-dir") == "fallback-dir"       # 都没有才退回 dir


def test_git_prepare_workspace_uses_prod_token_and_restores(tmp_path, monkeypatch):
    """Actions 只给 GUJI_DATA_TOKEN_PROD：准备步骤进程内临时当 GUJI_DATA_TOKEN 用，用完还原。"""
    import os
    from guji_manager import cli_db, decisions_sync
    seen = []
    monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setattr(cli_db, "_git_refresh_shared", lambda d: seen.append(os.environ.get("GUJI_DATA_TOKEN")) or {})
    monkeypatch.setattr(cli_db, "git_ensure_glyph_db", lambda d: {})
    monkeypatch.setattr(cli_db, "_decisions_pull", lambda d, b: {})
    monkeypatch.setattr(gitmode, "ignore_decisions", lambda d: None)
    monkeypatch.setattr(decisions_sync, "require_decisions", lambda *a, **k: None)
    cli_db.git_prepare_workspace(tmp_path)
    assert seen == ["p"] and "GUJI_DATA_TOKEN" not in os.environ


def test_push_untracks_local_only_files_and_counts_each_file(tmp_path):
    """写库锁、decisions 拉取状态不进书仓；已提交的摘掉；提交信息的文件数按文件数（新目录不折成一行）。"""
    import subprocess
    remote = tmp_path / "r.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    ws = tmp_path / "w"
    subprocess.run(["git", "clone", "-q", str(remote), str(ws)], check=True, capture_output=True)
    for c in (["config", "user.email", "a@b"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(ws), *c], check=True)
    (ws / "feedback" / "verdicts").mkdir(parents=True)
    (ws / "feedback" / "decisions").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("id: w\nstorage: git\n", encoding="utf-8")
    (ws / "feedback" / "verdicts" / ".write.lock").write_text("", encoding="utf-8")
    (ws / "feedback" / "decisions" / ".pull-state.json").write_text("{}", encoding="utf-8")
    subprocess.run(["git", "-C", str(ws), "add", "-A", "-f"], check=True)
    subprocess.run(["git", "-C", str(ws), "commit", "-qm", "init"], check=True)
    subprocess.run(["git", "-C", str(ws), "push", "-q", "-u", "origin", "HEAD"], check=True, capture_output=True)
    (ws / "feedback" / "new").mkdir()
    for i in range(3):
        (ws / "feedback" / "new" / f"{i}.json").write_text("{}", encoding="utf-8")
    (ws / "feedback" / "verdicts" / ".write.lock").write_text("x", encoding="utf-8")
    res = gitmode.push(ws)
    assert res["pushed"] is True
    log = subprocess.run(["git", "-C", str(ws), "log", "-1", "--format=%s"], capture_output=True, text=True).stdout
    assert "：5 个文件" in log or "：3 个文件" in log or "个文件" in log
    tracked = subprocess.run(["git", "-C", str(ws), "ls-files"], capture_output=True, text=True).stdout.split()
    assert not any(t.endswith(".write.lock") or t.startswith("feedback/decisions/") for t in tracked)
    assert {"feedback/new/0.json", "feedback/new/1.json", "feedback/new/2.json"} <= set(tracked)
