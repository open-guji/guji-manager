"""`guji-manager api`（只读 JSON 接口）。全部离线：数据源是本机 SQLite 文件或假的 Worker，不发任何网络请求。"""
import io
import json
import os
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

import guji_manager
from guji_manager import cli, dbconfig
from guji_manager.api import access, ops

PKG = Path(guji_manager.__file__).parent
READ, RO = "read-token-0123456789", "jobs-ro-token-0123456789"
WRITE = {"GUJI_DATA_TOKEN": "write-token-AAAAAAAA", "GUJI_DATA_TOKEN_PROD": "prod-token-BBBBBBBB",
         "GUJI_DATA_TOKEN_EXP": "exp-token-CCCCCCCC", "JOBSDB_TOKEN": "jobs-rw-token-DDDDDDDD"}
SECRET_HOST = "secret-host.internal.example"


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    for k in (*WRITE, "GUJI_DATA_TOKEN_READ", "JOBSDB_TOKEN_RO", "GUJI_DB_CONFIG", "GUJI_DATA_SQLITE",
              "GUJI_DATA_BRANCH", "GUJI_JOBS_URL", "GUJI_DATA_URL", "JOBSDB_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(dbconfig, "USER_FILE", tmp_path / "no-user-config.toml")

    def no_network(*a, **kw):
        raise AssertionError("测试不许联网")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    monkeypatch.setattr(access, "_open", no_network)


@pytest.fixture
def run(capsys, tmp_path):
    """→ (退出码, 返回对象, stderr)；顺带断言 stdout 恰好是一个 JSON 对象。"""
    def go(op, params=None, *, raw: str | None = None, argv: list[str] | None = None):
        if argv is None:
            argv = [op, "--json"]
            if params is not None or raw is not None:
                f = tmp_path / "request.json"
                f.write_text(raw if raw is not None else json.dumps({"params": params}), encoding="utf-8")
                argv += ["--input", str(f)]
        capsys.readouterr()
        code = cli.main(["api", *argv])
        out, err = capsys.readouterr()
        assert out.endswith("\n") and out.count("\n") == 1, out
        body = json.loads(out)
        assert body["api_version"] == 1 and body["ok"] is (code == 0)
        return code, body, err
    return go


# ---------------------------------------------------------------- 假数据源：本机 SQLite

def _central(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript((PKG / "datastore" / "schema_d1.sql").read_text(encoding="utf-8"))
    con.execute("PRAGMA foreign_keys = OFF")
    for i in range(1, 8):
        extra = {"a31.main": {"label": f"r{i}"}, "cv.pack": {"label": "r0"}}
        con.execute("INSERT INTO progress_volume (book_id, vol, vol_order, ws, cv_book, stage, proofing, "
                    "pending_review, extra) VALUES ('bk', ?, ?, 'ws1', ?, 'rough', 1, ?, ?)",
                    (f"{i:02d}", i, f"vol{i:02d}", i * 10, json.dumps(extra)))

    def item(iid, vol, cell, u, line, reason, state="open"):
        raw = {"u": u, "doc": {"pending_reason": reason, "ref": {"c": "曰"}, "img": "x" * 100}}
        con.execute("INSERT INTO pending_items (ws, src_path, src_line, item_id, ver, book, vol, cell, state, at, raw, "
                    "rev) VALUES ('ws1', 'p/001.items.jsonl', ?, ?, 1, 'bk', ?, ?, ?, '2026-11-01', ?, 1)",
                    (line, iid, vol, cell, state, json.dumps(raw, ensure_ascii=False)))
    item("pi_a", "01", "2:1:1", 11, 1, "hard_pair")
    item("pi_b", "01", "10:1:1", 12, 2, "ref_gap")
    item("pi_c", "01", "2:1:2", 13, 3, "hard_pair")
    item("pi_d", "02", "1:1:1", 21, 4, "hard_pair")
    item("pi_e", "01", "1:1:1", 14, 5, "hard_pair", state="resolved")
    ev = {"payload": {"v": "confirm", "level": "human"},
          "target": {"unit": "cell", "key": "01:2:1:2", "anchor": {"u": 13}}}
    con.execute("INSERT INTO events (ws, src_path, id, stream, book, kind, actor, ts, src_line, raw, rev) VALUES "
                "('ws1', 'e.jsonl', 'ev1', 'events', 'bk', 'confirm', 'user', '2026-11-27T00:00:00Z', 1, ?, 1)",
                (json.dumps(ev),))
    con.execute("INSERT INTO text_decision (ws, id, book, unit, u, cell_key, kind, value, level, submitted_by, source, batch, ts, note, extra, confirmed) "
                "VALUES ('ws1', 'ev1', 'bk', 'cell', 13, '01:2:1:2', 'confirm', '字', 'human', 'user', '', 'B', '2026-11-27T00:00:00Z', '', '{}', 1)")
    con.commit()
    con.close()


def _jobs(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript((PKG / "jobs" / "schema_d1.sql").read_text(encoding="utf-8"))
    for i in range(1, 6):
        spec = {"pipeline": "p", "env": {"GUJI_X": "1"}, "run": [["status"]]}
        err = f"连不上 https://{SECRET_HOST}/x 与 10.1.2.3:5432，令牌 {WRITE['GUJI_DATA_TOKEN_PROD']}" if i == 5 else None
        con.execute("INSERT INTO job (id, kind, book, book_id, spec, spec_hash, status, submitted_by, error) "
                    "VALUES (?, 'rerun', 'vol01', 'bk', ?, ?, ?, 'A1', ?)",
                    (i, json.dumps(spec), f"h{i}", "failed" if i == 5 else "queued", err))
    con.execute("INSERT INTO attempt (job_id, n, worker, host, lease_until, log_tail) "
                "VALUES (5, 1, 'w1', 'hostname-x', '2026-11-01T00:00:00.000Z', 'log text')")
    for i in range(1, 6):
        con.execute("INSERT INTO event (job_id, msg) VALUES (5, ?)", (f"e{i}",))
    con.execute("INSERT INTO result (job_id, kind, name, location, data) VALUES (5, 'pack', 'r1', 'products/x', '{}')")
    con.commit()
    con.close()


@pytest.fixture
def local(monkeypatch, tmp_path):
    """两个库都指到本机 SQLite 文件。"""
    c, j = tmp_path / "central.db", tmp_path / "jobs.db"
    _central(c)
    _jobs(j)
    cfg = tmp_path / "db.toml"
    cfg.write_text(f'[jobs]\ndriver = "sqlite"\npath = "{j.as_posix()}"\n', encoding="utf-8")
    monkeypatch.setenv("GUJI_DB_CONFIG", str(cfg))
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(c))
    return c, j


# ---------------------------------------------------------------- 假数据源：Worker

class FakeWorker:
    def __init__(self, roles=None):
        self.roles = roles if roles is not None else {READ: "read", RO: "jobsread"}
        self.seen: list[tuple[str, str, str]] = []      # (方法, 路径, 令牌)
        self.packs: dict[str, dict] = {}
        self.sql_rows = {"columns": ["book_id"], "rows": []}

    def pack(self, label, main_at=None, book="vol01", **man):
        pre = f"products/ws1/{book}"
        self.packs[f"{pre}/{label}/manifest.json"] = {"label": label, "cv_version": "0.9.16", "parts": [{}], **man}
        if main_at:
            self.packs[f"{pre}/main-ptr/{main_at}-{label}.json"] = {"label": label}

    def open(self, req, *a, **kw):
        u = urllib.parse.urlsplit(req.full_url)
        tok = (req.get_header("Authorization") or "").removeprefix("Bearer ")
        method = req.get_method()
        self.seen.append((method, u.path, tok))

        def fail(code):
            raise urllib.error.HTTPError(req.full_url, code, f"boom {SECRET_HOST} {tok}", {},
                                         io.BytesIO(json.dumps({"error": "x", "message": f"{tok} {SECRET_HOST}"}).encode()))
        if tok not in self.roles:
            fail(401)
        if u.path == "/v1/whoami" and method == "GET":
            body = {"role": self.roles[tok]}
        elif u.path == "/v1/sql" and method == "POST":
            sent = json.loads(req.data)
            assert set(sent) == {"query"} and sent["query"]["sql"].lstrip().upper().startswith("SELECT"), sent
            body = self.sql_rows
        elif u.path == "/v1/packs" and method == "GET":
            pre = urllib.parse.parse_qs(u.query)["prefix"][0]
            body = {"packs": [{"key": k} for k in sorted(self.packs) if k.startswith(pre)]}
        elif u.path.startswith("/v1/packs/") and method == "GET":
            key = urllib.parse.unquote(u.path[len("/v1/packs/"):])
            if key not in self.packs:
                fail(404)
            body = self.packs[key]
        else:
            raise AssertionError(f"不该发的请求 {method} {u.path}")
        return io.BytesIO(json.dumps(body).encode())


@pytest.fixture
def worker(monkeypatch):
    w = FakeWorker()
    monkeypatch.setattr(access, "_open", w.open)
    monkeypatch.setattr(urllib.request, "urlopen", w.open)
    monkeypatch.setenv("GUJI_DATA_URL", f"https://{SECRET_HOST}")
    monkeypatch.setenv("GUJI_JOBS_URL", f"https://{SECRET_HOST}")
    return w


def _tokens(monkeypatch, read=True, write=True):
    if read:
        monkeypatch.setenv("GUJI_DATA_TOKEN_READ", READ)
        monkeypatch.setenv("JOBSDB_TOKEN_RO", RO)
    if write:
        for k, v in WRITE.items():
            monkeypatch.setenv(k, v)


def _no_leak(*texts):
    blob = " ".join(json.dumps(t, ensure_ascii=False) if isinstance(t, dict) else t for t in texts)
    for s in (READ, RO, *WRITE.values(), SECRET_HOST, "10.1.2.3"):
        assert s not in blob


# ---------------------------------------------------------------- describe、命令行、请求文件

def test_describe(run):
    code, body, _ = run("describe")
    assert code == 0
    names = [o["name"] for o in body["data"]["operations"]]
    assert names == list(ops.OPS) and 5 <= len(names) <= 8
    assert all(o["mode"] == "read" for o in body["data"]["operations"])
    lim = body["data"]["operations"][names.index("pending_list")]["params"]["limit"]
    assert (lim["default"], lim["min"], lim["max"]) == (50, 1, 200)
    assert {e["code"] for e in body["data"]["errors"]} >= {"credential_missing", "invalid_params"}
    code, body, _ = run("describe", {"name": "job_get"})
    assert [o["name"] for o in body["data"]["operations"]] == ["job_get"]
    assert run("describe", {"name": "nope"})[1]["error"]["code"] == "unknown_operation"


@pytest.mark.parametrize("argv", [[], ["--json"], ["describe", "--sql", "SELECT 1"], ["describe", "--help"],
                                  ["describe", "extra"], ["describe", "--inp", "x"]])
def test_bad_argv_is_json(run, argv):
    code, body, _ = run(None, argv=argv)
    assert code == 2 and body["error"]["code"] == "invalid_request" and body["op"] is None


@pytest.mark.parametrize("name", ["push", "sql", "SELECT * FROM job", WRITE["JOBSDB_TOKEN"]])
def test_unknown_operation_not_echoed(run, name):
    code, body, err = run(name)
    assert code == 2 and body["error"]["code"] == "unknown_operation" and body["op"] is None
    assert name not in json.dumps(body) and name not in err


@pytest.mark.parametrize("raw", ["", "[]", "{", '{"op": "x"}', '{"params": []}', '{"api_version": 2}',
                                 '{"api_version": true}', '{"params": {}, "x": 1}', " " * 70_000])
def test_bad_request_file(run, raw):
    code, body, _ = run("describe", raw=raw)
    assert code == 2 and body["error"]["code"] == "invalid_request"


def test_request_file_bom_stdin_missing(run, monkeypatch, tmp_path):
    f = tmp_path / "bom.json"
    f.write_bytes(b'\xef\xbb\xbf{"api_version": 1, "params": {}}')
    assert run(None, argv=["describe", "--input", str(f)])[0] == 0
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b'{"params": {"name": "describe"}}')))
    assert run(None, argv=["describe", "--input", "-"])[0] == 0
    code, body, _ = run(None, argv=["describe", "--input", str(tmp_path / "secret-dir" / "no.json")])
    assert code == 2 and "secret-dir" not in json.dumps(body)


@pytest.mark.parametrize("op,params", [
    ("volume_status", {"limit": 0}), ("volume_status", {"limit": 201}), ("volume_status", {"limit": "10"}),
    ("volume_status", {"limit": True}), ("volume_status", {"offset": -1}), ("volume_status", {"offset": 100001}),
    ("volume_status", {"stage": "done"}), ("volume_status", {"book_id": "a' OR 1=1 --"}),
    ("volume_status", {"table": "events"}), ("volume_status", {"sql": "SELECT 1"}),
    ("pack_list", {"ws": "ws1"}), ("pack_list", {"ws": "..", "book": "vol01"}),
    ("pack_list", {"ws": "ws1", "book": "a/b"}), ("pack_list", {"ws": "ws1", "book": "v", "limit": 41}),
    ("pack_get", {"ws": "ws1", "book": "v", "label": "../x"}), ("pack_get", {"ws": "ws1", "book": "v", "key": "k"}),
    ("pack_get", {"ws": "ws1\n", "book": "v"}), ("pending_stats", {"ws": "ws1"}),
    ("pending_list", {"ws": "ws1", "book_id": "bk", "vol": "vol01"}),
    ("pending_list", {"ws": "ws1", "book_id": "bk", "vol": 1}),
    ("job_list", {"status": "done"}), ("job_list", {"limit": 101}), ("job_list", {"offset": 1001}),
    ("job_get", {}), ("job_get", {"id": "5"}), ("job_get", {"id": 0}), ("job_get", {"id": 1.5}),
    ("job_get", {"id": 1, "events_limit": 201}),
])
def test_invalid_params(run, monkeypatch, op, params):
    _tokens(monkeypatch)            # 参数不合法就不该走到连库（连了会撞上「不许联网」）
    code, body, _ = run(op, params)
    assert code == 2 and body["error"]["code"] == "invalid_params" and body["op"] == op


# ---------------------------------------------------------------- 各操作（本机 SQLite）

def test_volume_status_pages(run, local):
    code, body, _ = run("volume_status", {"book_id": "bk", "limit": 3})
    assert code == 0, body
    assert [v["vol"] for v in body["data"]["volumes"]] == ["01", "02", "03"]
    assert body["page"] == {"limit": 3, "offset": 0, "returned": 3, "has_more": True, "next_offset": 3}
    v = body["data"]["volumes"][0]
    assert v["proofing"] is True and v["board_main_label"] == "r1" and v["board_pack_label"] == "r0"
    assert "extra" not in v and v["cv_book"] == "vol01"
    page = run("volume_status", {"limit": 3, "offset": 6})[1]
    assert [v["vol"] for v in page["data"]["volumes"]] == ["07"]
    assert page["page"]["has_more"] is False and page["page"]["next_offset"] is None
    assert [v["vol"] for v in run("volume_status", {"vol": "002"})[1]["data"]["volumes"]] == ["02"]
    assert run("volume_status", {"stage": "fine"})[1]["data"]["volumes"] == []


def test_job_list_and_get(run, local):
    code, body, _ = run("job_list", {"limit": 2})
    assert code == 0, body
    assert [j["id"] for j in body["data"]["jobs"]] == [1, 2] and body["page"]["next_offset"] == 2
    assert [j["id"] for j in run("job_list", {"limit": 2, "offset": 4})[1]["data"]["jobs"]] == [5]
    assert [j["id"] for j in run("job_list", {"status": "failed"})[1]["data"]["jobs"]] == [5]
    assert body["data"]["jobs"][0]["created_at"].endswith("Z") and "spec" not in body["data"]["jobs"][0]
    code, body, _ = run("job_get", {"id": 5, "events_limit": 2, "events_offset": 1})
    d = body["data"]
    assert [e["msg"] for e in d["events"]] == ["e4", "e3"] and d["events_page"]["total"] == 5
    assert d["events_page"]["next_offset"] == 3
    assert d["job"]["spec"] == {"pipeline": "p"}
    assert "log_tail" not in d["attempts"][0] and "host" not in d["attempts"][0]
    assert d["results"] == [{"id": 1, "kind": "pack", "name": "r1", "at": d["results"][0]["at"]}]
    code, body, _ = run("job_get", {"id": 99})
    assert code == 4 and body["error"]["code"] == "not_found"


def test_free_text_scrubbed(run, local, monkeypatch):
    _tokens(monkeypatch)
    body = run("job_get", {"id": 5})[1]
    assert "<url>" in body["data"]["job"]["error"] and "<ip>" in body["data"]["job"]["error"]
    _no_leak(body, run("job_list", {})[1])


def test_pending(run, local):
    pytest.importorskip("open_guji_cv")        # 扣已落定要装 cv
    code, body, _ = run("pending_stats", {"ws": "ws1", "book_id": "bk"})
    assert code == 0, body
    d = body["data"]
    assert d["total"] == 3 and d["by_reason"] == {"hard_pair": 2, "ref_gap": 1}      # pi_c 已落定、pi_e 不是 open
    assert [(v["vol"], v["total"]) for v in d["by_vol"]] == [("001", 2), ("002", 1)]
    body = run("pending_list", {"ws": "ws1", "book_id": "bk", "limit": 2})[1]
    assert [i["id"] for i in body["data"]["items"]] == ["pi_a", "pi_b"]             # 页码按数值排：2 在 10 前
    assert body["page"]["total"] == 3 and body["page"]["next_offset"] == 2
    assert "img" not in body["data"]["items"][0]["card"]
    body = run("pending_list", {"ws": "ws1", "book_id": "bk", "vol": "1", "reason": "ref_gap"})[1]
    assert [i["id"] for i in body["data"]["items"]] == ["pi_b"]


def test_pending_without_cv(run, local, monkeypatch):
    monkeypatch.setitem(sys.modules, "guji_manager.review.settle_sync", None)
    monkeypatch.delattr(sys.modules.get("guji_manager.review") or guji_manager, "settle_sync", raising=False)
    code, body, _ = run("pending_stats", {"ws": "ws1", "book_id": "bk"})
    assert code == 5 and body["error"]["code"] == "dependency_missing"


def test_sqlite_is_readonly_and_never_created(run, local, monkeypatch, tmp_path):
    conn = access.Access(dict(os.environ)).central()
    with pytest.raises(access.ApiError):
        conn.execute("DELETE FROM progress_volume")
    with pytest.raises(sqlite3.OperationalError):
        conn.backend.inner.db.execute("DELETE FROM progress_volume")
    conn.close()
    missing = tmp_path / "missing.db"
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(missing))
    code, body, _ = run("volume_status")
    assert code == 5 and body["error"]["code"] == "config_error" and not missing.exists()
    assert "missing" not in json.dumps(body)


def test_packs_need_worker(run, local):
    code, body, _ = run("pack_list", {"ws": "ws1", "book": "vol01"})
    assert code == 5 and body["error"]["code"] == "unsupported_backend"


# ---------------------------------------------------------------- 凭据

CALLS = [("volume_status", {}, "GUJI_DATA_TOKEN_READ"),
         ("pack_list", {"ws": "ws1", "book": "vol01"}, "GUJI_DATA_TOKEN_READ"),
         ("pack_get", {"ws": "ws1", "book": "vol01"}, "GUJI_DATA_TOKEN_READ"),
         ("pending_stats", {"ws": "ws1", "book_id": "bk"}, "GUJI_DATA_TOKEN_READ"),
         ("pending_list", {"ws": "ws1", "book_id": "bk"}, "GUJI_DATA_TOKEN_READ"),
         ("job_list", {}, "JOBSDB_TOKEN_RO"), ("job_get", {"id": 1}, "JOBSDB_TOKEN_RO")]


def test_calls_cover_every_op():
    assert {c[0] for c in CALLS} == set(ops.OPS) - {"describe"}
    assert all(ops.OPS[o].credential == env for o, _, env in CALLS)


@pytest.mark.parametrize("write", [False, True], ids=["没有任何令牌", "只有可写令牌"])
@pytest.mark.parametrize("op,params,env", CALLS)
def test_no_readonly_token(run, worker, monkeypatch, write, op, params, env):
    _tokens(monkeypatch, read=False, write=write)
    code, body, err = run(op, params)
    assert code == 3 and body["error"]["code"] == "credential_missing"
    assert body["error"]["details"]["env"] == env
    assert worker.seen == []                      # 一个请求都没发，更没拿写令牌去试
    _no_leak(body, err)


@pytest.mark.parametrize("role", ["main", "exp", "jobs", "web", None])
@pytest.mark.parametrize("op,params,env", [CALLS[0], CALLS[1], CALLS[5]])
def test_write_token_in_readonly_var(run, worker, monkeypatch, role, op, params, env):
    """变量名对、值却是可写令牌（或问不出角色）：问过 whoami 就停，不读数据。"""
    bad = WRITE["GUJI_DATA_TOKEN_PROD"]
    worker.roles = {bad: role}
    monkeypatch.setenv(env, bad)
    code, body, err = run(op, params)
    assert code == 3 and body["error"]["code"] == "credential_not_readonly", body
    assert [(m, p) for m, p, _ in worker.seen] == [("GET", "/v1/whoami")]
    _no_leak(body, err)


def test_roles_do_not_cross(run, worker, monkeypatch):
    monkeypatch.setenv("JOBSDB_TOKEN_RO", READ)          # 中心库只读令牌不能当任务库只读令牌
    assert run("job_list")[1]["error"]["code"] == "credential_not_readonly"


@pytest.mark.parametrize("value", ["$GUJI_DATA_TOKEN_PROD", "abc def-ghijklmn", "令牌令牌令牌令牌令牌"])
def test_malformed_token(run, worker, monkeypatch, value):
    _tokens(monkeypatch, read=False)
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", value)
    code, body, _ = run("volume_status")
    assert code == 3 and body["error"]["code"] == "credential_rejected" and worker.seen == []
    assert value not in json.dumps(body, ensure_ascii=False)


def test_only_read_token_is_sent(run, worker, monkeypatch):
    _tokens(monkeypatch)
    worker.pack("r1", main_at="20261101T000000Z")
    for op, params, env in CALLS:
        if op.startswith("pending"):
            worker.sql_rows = {"columns": ["item_id", "ver", "vol", "cell", "state", "at", "raw"], "rows": []}
        elif op == "volume_status":
            worker.sql_rows = {"columns": [*ops.VOLUME_COLS, "extra"], "rows": []}
        elif op == "job_get":
            worker.sql_rows = {"columns": ["id"], "rows": []}
        else:
            worker.sql_rows = {"columns": ["id"], "rows": []}
        worker.seen.clear()
        code, body, _ = run(op, params)
        assert code == (4 if op == "job_get" else 0), (op, body)
        want = RO if env == "JOBSDB_TOKEN_RO" else READ
        assert {t for _, _, t in worker.seen} == {want}, op
        assert worker.seen[0][1] == "/v1/whoami"
        assert all(m == "GET" or p == "/v1/sql" for m, p, _ in worker.seen)


def test_credentials_hidden_during_op_and_restored(run, local, monkeypatch):
    _tokens(monkeypatch)
    seen = {}

    def spy(acc, p):
        seen.update(os.environ)
        seen["child"] = subprocess.run([sys.executable, "-c", "import os,json;print(json.dumps(dict(os.environ)))"],
                                       capture_output=True, text=True).stdout
        print("操作里的打印")
        return {"echo": f"x {WRITE['JOBSDB_TOKEN']} Bearer abcdef"}, None
    monkeypatch.setitem(ops.OPS, "describe", ops.Op("describe", "", {}, spy, {}))
    code, body, err = run("describe")
    assert code == 0 and body["data"]["echo"] == "x *** Bearer ***"
    assert "操作里的打印" in err                       # 打印改道 stderr，stdout 仍只有 JSON（run 里断言）
    blob = json.dumps(seen)
    for s in (READ, RO, *WRITE.values()):
        assert s not in blob
    assert os.environ["GUJI_DATA_TOKEN_PROD"] == WRITE["GUJI_DATA_TOKEN_PROD"]
    assert os.environ["JOBSDB_TOKEN_RO"] == RO


# ---------------------------------------------------------------- 产物包

def test_pack_ops(run, worker, monkeypatch):
    _tokens(monkeypatch)
    worker.pack("r1", main_at="20261101T000000Z", note=f"见 https://{SECRET_HOST}/a")
    worker.pack("r2", main_at="20261102T000000Z", purity={"pure": False}, bytes=7)
    worker.pack("r3")
    code, body, _ = run("pack_list", {"ws": "ws1", "book": "vol01", "limit": 2})
    assert code == 0, body
    assert body["data"]["main"] == {"at": "20261102T000000Z", "label": "r2"}
    assert [(p["label"], p["is_main"]) for p in body["data"]["packs"]] == [("r1", False), ("r2", True)]
    assert body["page"]["next_offset"] == 2 and body["page"]["total"] == 3
    assert not any(p.endswith("r3/manifest.json") for _, p, _ in worker.seen)   # 只取本页的 manifest
    _no_leak(body)
    body = run("pack_get", {"ws": "ws1", "book": "vol01"})[1]
    p = body["data"]["pack"]
    assert (p["label"], p["is_main"], p["pure"], p["bytes"], p["n_parts"]) == ("r2", True, False, 7, 1)
    assert "parts" not in p
    assert run("pack_get", {"ws": "ws1", "book": "vol01", "label": "r3"})[1]["data"]["pack"]["is_main"] is False
    code, body, _ = run("pack_get", {"ws": "ws1", "book": "vol01", "label": "r9"})
    assert code == 4 and body["error"]["code"] == "not_found"
    code, body, _ = run("pack_get", {"ws": "ws1", "book": "vol09"})
    assert code == 4 and body["error"]["details"] == {"has_main": False}


# ---------------------------------------------------------------- 错误不泄露

@pytest.mark.parametrize("status,code,exit_code", [(401, "credential_rejected", 3), (403, "credential_rejected", 3),
                                                   (400, "upstream_error", 6), (503, "upstream_unavailable", 6)])
@pytest.mark.parametrize("op,params,env", [CALLS[0], CALLS[1], CALLS[5]])
def test_http_errors_are_fixed_text(run, monkeypatch, status, code, exit_code, op, params, env):
    _tokens(monkeypatch)
    monkeypatch.setenv("GUJI_DATA_URL", f"https://{SECRET_HOST}")

    def boom(req, *a, **kw):
        raise urllib.error.HTTPError(req.full_url, status, f"{SECRET_HOST} {READ} {RO}", {},
                                     io.BytesIO(f'{{"message": "{READ} {SECRET_HOST}"}}'.encode()))
    monkeypatch.setattr(access, "_open", boom)
    rc, body, err = run(op, params)
    assert (rc, body["error"]["code"]) == (exit_code, code), body
    _no_leak(body, err)


@pytest.mark.parametrize("exc", [urllib.error.URLError(f"no route to {SECRET_HOST}"),
                                 RuntimeError(f"{READ} {SECRET_HOST}")])
@pytest.mark.parametrize("op,params,env", [CALLS[0], CALLS[5]])
def test_failure_after_whoami(run, worker, monkeypatch, exc, op, params, env):
    """whoami 过了、查询时断线：走现有连库代码（带重试），错误原文仍不外传。"""
    _tokens(monkeypatch)
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)

    def boom(*a, **kw):
        raise exc
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    code, body, err = run(op, params)
    assert code == 6 and body["error"]["code"] in ("upstream_unavailable", "upstream_error"), body
    _no_leak(body, err)


def test_exp_branch_packs_without_cv(run, worker, monkeypatch):
    _tokens(monkeypatch)
    monkeypatch.setenv("GUJI_DATA_BRANCH", "exp/GUJI-1-x")
    monkeypatch.setitem(sys.modules, "open_guji_cv", None)
    monkeypatch.setitem(sys.modules, "open_guji_cv.manager_api", None)
    monkeypatch.setitem(sys.modules, "open_guji_cv.datastore", None)
    monkeypatch.setitem(sys.modules, "open_guji_cv.datastore.client", None)
    from guji_manager import _cv
    monkeypatch.delitem(vars(_cv), "is_exp_branch", raising=False)
    code, body, _ = run("pack_list", {"ws": "ws1", "book": "vol01"})
    assert code == 5 and body["error"]["code"] == "dependency_missing", body


def test_internal_error_and_system_exit(run, monkeypatch):
    for exc in (ValueError(f"{READ} {SECRET_HOST}"), SystemExit(f"{READ} {SECRET_HOST}")):
        def boom(acc, p, exc=exc):
            raise exc
        monkeypatch.setitem(ops.OPS, "describe", ops.Op("describe", "", {}, boom, {}))
        code, body, err = run("describe")
        assert code == 1 and body["error"]["code"] == "internal_error"
        _no_leak(body, err)


@pytest.mark.parametrize("url", ["http://secret-host.internal.example", "wss://secret-host.internal.example", "x"])
def test_non_https_url_refused(run, worker, monkeypatch, url):
    _tokens(monkeypatch)
    monkeypatch.setenv("GUJI_DATA_URL", url)
    code, body, err = run("volume_status")
    assert code == 5 and body["error"]["code"] == "config_error" and worker.seen == []
    _no_leak(body, err)


def test_bad_config_file(run, monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_DB_CONFIG", str(tmp_path / "secret-dir" / "nope.toml"))
    code, body, err = run("job_list")
    assert code == 5 and body["error"]["code"] == "config_error" and "secret-dir" not in json.dumps(body) + err


def test_non_d1_jobs_unsupported(run, monkeypatch, tmp_path):
    cfg = tmp_path / "pg.toml"
    cfg.write_text('[jobs]\ndriver = "postgres"\n', encoding="utf-8")
    monkeypatch.setenv("GUJI_DB_CONFIG", str(cfg))
    _tokens(monkeypatch)
    assert run("job_list")[1]["error"]["code"] == "unsupported_backend"


def test_redirect_not_followed():
    assert access._NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere.example") is None


# ---------------------------------------------------------------- 真进程

def test_real_process_stdout_is_ascii_json(local, tmp_path):
    env = {**os.environ, "PYTHONIOENCODING": "cp1252:strict", "PYTHONPATH": str(PKG.parent)}
    code = "import sys; from guji_manager.cli import main; sys.exit(main())"

    def go(*argv):
        return subprocess.run([sys.executable, "-c", code, "api", *argv], capture_output=True, env=env, cwd=tmp_path)
    for argv, rc in ((["describe", "--json"], 0), (["job_list"], 0), (["nope"], 2)):
        p = go(*argv)
        assert p.returncode == rc, p.stderr
        assert p.stdout.isascii() and len(p.stdout.splitlines()) == 1
        json.loads(p.stdout)
