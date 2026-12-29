"""路径限定的 pull／push／sync（``guji db … --only``，换包按条目对账，GM4 11-24）。"""

from __future__ import annotations

import pytest

#: 事件行是存储层桩（缺 ts／target），放行推库事件模型校验（见 tests/conftest.py `_event_stub_files`）
EVENT_STUBS = True
from pg_fixtures import _commit, _line, conn, repo  # noqa: F401  (fixtures)
from test_datastore_pull import _Cache, _workspace


EV = "feedback/events/b.jsonl"
BOOK = "books/vol03.yaml"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home"))
    for k in ("GUJI_WORKSPACE", "GUJI_GLYPH_DB", "GUJI_GLYPH_STORE", "GUJI_FEEDBACK_DIR"):
        monkeypatch.delenv(k, raising=False)


def _two(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore.importer import import_commit
    from guji_manager.datastore.sqlsource import SqlSource
    from guji_manager.datastore.workcopy import data_dir, pull
    files = _workspace(tmp_path)
    import_commit(conn, repo, _commit(repo, files, "c1"))
    cache = _Cache(tmp_path / "cache", {k[2:]: v for k, v in files.items()})
    src = SqlSource(conn)
    out = {}
    for name in ("a", "b"):
        monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / f"home-{name}"))
        d = tmp_path / name
        d.mkdir()
        (d / "workspace.yaml").write_bytes(files["W/workspace.yaml"])
        (d / ".central.json").write_text('{"ws": "tws", "branch": "main"}')
        pull(src, d, cache=cache)
        out[name] = (d, data_dir(d))
    return src, cache, out


def _add_event(data, eid, seq):
    (data / EV).write_bytes((data / EV).read_bytes() + (_line(id=eid, batch="b", seq=seq) + "\n").encode())


def test_norm_only_rejects_glyph_store_and_bad_paths():
    from guji_manager.datastore.workcopy_only import norm_only
    assert norm_only(["feedback/events/", "./books/vol03.yaml"]) == ("books/vol03.yaml", "feedback/events/")
    for bad in ("output/glyph_store/", "output/", "config/", "config/glyph-pack/g1/manifest.json", "../x",
                "workspace.yaml", "tmp/x.jsonl"):
        with pytest.raises(SystemExit):
            norm_only([bad])


def test_push_only_leaves_out_of_range_changes(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore.workcopy import local_changes, read_state
    from guji_manager.datastore.workcopy_only import push_only
    src, _cache, m = _two(repo, conn, tmp_path, monkeypatch)
    a, da = m["a"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    _add_event(da, "evt_b_2", 2)
    (da / BOOK).write_bytes(b"id: vol03\nx: 1\n")
    rev0 = read_state(da)["rev"]
    out = push_only(conn, a, ["feedback/events/"], actor="t")
    assert out["pushed"] == [EV]
    assert {r["id"] for r in src.rows("events", "tws")} >= {"evt_b_2"}
    assert next(src.rows("books", "tws"))["raw"] == "id: vol03\n"          # 范围外没推
    assert local_changes(a) == [BOOK]
    st = read_state(da)
    assert st["rev"] > rev0 and not st.get("only_revs")                    # 库里只有这次的改动：全局 rev 前进
    assert push_only(conn, a, ["feedback/events/"], actor="t")["action"] == "nothing"


def test_pull_only_takes_range_and_keeps_rest(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore.workcopy import push, read_state
    from guji_manager.datastore.workcopy_only import pull_only, push_only
    src, cache, m = _two(repo, conn, tmp_path, monkeypatch)
    (a, da), (b, db_) = m["a"], m["b"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    _add_event(da, "evt_b_2", 2)
    (da / BOOK).write_bytes(b"id: vol03\nx: 1\n")
    push(conn, a, actor="a")
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-b"))
    g = read_state(db_)["rev"]
    out = pull_only(src, b, [EV], cache=cache)
    assert out["written"] == 1 and (db_ / EV).read_bytes() == (da / EV).read_bytes()
    assert (db_ / BOOK).read_bytes() == b"id: vol03\n"                     # 范围外不拉
    st = read_state(db_)
    assert st["rev"] == g and st["only_revs"] == {EV: out["rev"]}
    _add_event(db_, "evt_b_3", 3)                                          # 范围内已是最新：可以直接推
    assert push_only(conn, b, [EV], actor="b")["pushed"] == [EV]
    assert read_state(db_)["rev"] == g                                     # 范围外库里有人改过：全局 rev 不动


def test_push_only_stale_then_sync_only_merges(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore.workcopy import StaleBase, local_changes, push, sync
    from guji_manager.datastore.workcopy_only import push_only, sync_only
    src, cache, m = _two(repo, conn, tmp_path, monkeypatch)
    (a, da), (b, db_) = m["a"], m["b"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    _add_event(da, "evt_b_2", 2)
    push(conn, a, actor="a")
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-b"))
    _add_event(db_, "evt_b_3", 3)
    with pytest.raises(StaleBase):
        push_only(conn, b, ["feedback/events/"], actor="b")
    out = sync_only(src, conn, b, ["feedback/events/"], actor="b", cache=cache)
    assert out["action"] == "merged+push" and out["merged"] == [EV]
    assert {"evt_b_2", "evt_b_3"} <= {r["id"] for r in src.rows("events", "tws")}
    assert sync_only(src, conn, b, ["feedback/events/"], actor="b", cache=cache)["action"] == "nothing"
    # 之后整体 sync 照常：库里只有自己推过的，没东西可拉可推
    assert sync(src, conn, b, actor="b", cache=cache)["action"] in ("nothing", "pulled")
    assert local_changes(b) == []


def test_push_only_ok_when_others_wrote_outside_range(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore.workcopy import local_changes, push, sync
    from guji_manager.datastore.workcopy_only import push_only
    src, cache, m = _two(repo, conn, tmp_path, monkeypatch)
    (a, da), (b, db_) = m["a"], m["b"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    _add_event(da, "evt_b_2", 2)
    push(conn, a, actor="a")
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-b"))
    (db_ / BOOK).write_bytes(b"id: vol03\ny: 2\n")
    assert push_only(conn, b, [BOOK], actor="b")["pushed"] == [BOOK]
    assert sync(src, conn, b, actor="b", cache=cache)["action"] == "pulled"  # 整体 sync 只把别人的事件拉下来
    assert local_changes(b) == [] and b"evt_b_2" in (db_ / EV).read_bytes()


def test_push_only_cut_midway_retries_cleanly(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """大批分段提交时中途断了（11-25 全唐文账：source_files 已登记、events 只进一半，再推以为没改动）：
    文件登记放最后写，断了文件仍算没推，重推补齐。"""
    from guji_manager.datastore import d1conn, workcopy_only
    from guji_manager.datastore.workcopy import local_changes
    from guji_manager.datastore.workcopy_only import push_only
    src, _cache, m = _two(repo, conn, tmp_path, monkeypatch)
    a, da = m["a"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    monkeypatch.setattr(workcopy_only, "STALE_TRIES", 1)                # 看断了之后的状态，不让推送自己重试补齐
    for i in range(2, 40):
        _add_event(da, f"evt_b_{i}", i)
    from guji_manager.datastore import importer
    monkeypatch.setattr(importer, "PIECE_BYTES", 2000)               # events 拆成好几组、几段提交
    monkeypatch.setattr(d1conn, "CHUNK_STMTS", 3)
    real, calls = conn.backend.batch, []

    def flaky(stmts, guard=None):
        calls.append(1)
        if len(calls) == 3:
            raise d1conn.Stale("库在你读取之后被别人写过", *conn.backend.heads())
        return real(stmts, guard)
    monkeypatch.setattr(conn.backend, "batch", flaky)
    with pytest.raises(d1conn.Stale):
        push_only(conn, a, ["feedback/events/"], actor="t")
    monkeypatch.setattr(conn.backend, "batch", real)
    have = {r["id"] for r in src.rows("events", "tws")}
    assert not {f"evt_b_{i}" for i in range(2, 40)} <= have          # 确实只进了一部分
    assert local_changes(a) == [EV]                                    # 文件没登记：本地仍算有改动
    out = push_only(conn, a, ["feedback/events/"], actor="t")
    assert out["pushed"] == [EV]
    assert {f"evt_b_{i}" for i in range(2, 40)} <= {r["id"] for r in src.rows("events", "tws")}
    assert push_only(conn, a, ["feedback/events/"], actor="t")["action"] == "nothing"


def test_push_only_on_partial_copy_ok_unless_range_hits_exclude(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """按 ``run`` 排除拉的部分副本：范围和没拉的前缀不相交就能 --only 推（执行机补身份账），相交、整体推照旧拒。"""
    from guji_manager.datastore.workcopy import push, read_state, write_state
    from guji_manager.datastore.workcopy_only import push_only, sync_only
    src, cache, m = _two(repo, conn, tmp_path, monkeypatch)
    a, da = m["a"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    st = read_state(da)
    write_state(da, **{**st, "exclude": ["feedback/lists/proofing/"]})
    _add_event(da, "evt_b_2", 2)
    out = push_only(conn, a, ["feedback/events/"], actor="t")
    assert out["pushed"] == [EV]
    assert {r["id"] for r in src.rows("events", "tws")} >= {"evt_b_2"}
    assert read_state(da)["exclude"] == ["feedback/lists/proofing/"]       # 还是部分副本
    _add_event(da, "evt_b_3", 3)
    assert sync_only(src, conn, a, ["feedback/events/"], actor="t", cache=cache)
    for bad in (["feedback/lists/"], ["feedback/lists/proofing/x.jsonl"]):
        with pytest.raises(SystemExit, match="部分副本"):
            push_only(conn, a, bad, actor="t")
    with pytest.raises(SystemExit, match="部分副本"):
        push(conn, a, actor="t")


def test_push_only_retries_on_stale(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore import importer, workcopy_only
    src, _cache, m = _two(repo, conn, tmp_path, monkeypatch)
    a, da = m["a"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    monkeypatch.setattr(workcopy_only, "STALE_WAIT_S", 0)
    real, calls = importer.import_scans, []

    class Stale(Exception):
        pass

    def flaky(*a_, **k):
        calls.append(1)
        if len(calls) < 3:
            raise Stale("库在你读取之后被别人写过")
        return real(*a_, **k)

    monkeypatch.setattr(importer, "import_scans", flaky)
    _add_event(da, "evt_b_2", 2)
    assert workcopy_only.push_only(conn, a, ["feedback/events/"], actor="t")["pushed"] == [EV]
    assert len(calls) == 3 and "evt_b_2" in {r["id"] for r in src.rows("events", "tws")}
    calls.clear()
    monkeypatch.setattr(workcopy_only, "STALE_TRIES", 2)
    _add_event(da, "evt_b_3", 3)
    with pytest.raises(Stale):
        workcopy_only.push_only(conn, a, ["feedback/events/"], actor="t")


def test_push_only_cut_midway_then_retry_completes(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """同上，但不关重试：中途撞 Stale 后自己重读重推补齐，自己写进去的半批不被当成别人改的。"""
    from guji_manager.datastore import d1conn, importer, workcopy_only
    from guji_manager.datastore.workcopy import local_changes
    src, _cache, m = _two(repo, conn, tmp_path, monkeypatch)
    a, da = m["a"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    monkeypatch.setattr(workcopy_only, "STALE_WAIT_S", 0)
    for i in range(2, 40):
        _add_event(da, f"evt_b_{i}", i)
    monkeypatch.setattr(importer, "PIECE_BYTES", 2000)
    monkeypatch.setattr(d1conn, "CHUNK_STMTS", 3)
    real, calls = conn.backend.batch, []

    def flaky(stmts, guard=None):
        calls.append(1)
        if len(calls) == 3:
            raise d1conn.Stale("库在你读取之后被别人写过", *conn.backend.heads())
        return real(stmts, guard)
    monkeypatch.setattr(conn.backend, "batch", flaky)
    assert workcopy_only.push_only(conn, a, ["feedback/events/"], actor="t")["pushed"] == [EV]
    assert {f"evt_b_{i}" for i in range(2, 40)} <= {r["id"] for r in src.rows("events", "tws")}
    assert local_changes(a) == []


def test_push_only_retry_stops_when_range_changed_by_others(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """撞 Stale 后重读：范围内文件这时已被别人推过，报 StaleBase（要 sync 合并），不覆盖。"""
    from guji_manager.datastore import importer, workcopy_only
    from guji_manager.datastore.workcopy import StaleBase, push
    src, _cache, m = _two(repo, conn, tmp_path, monkeypatch)
    (a, da), (b, db_) = m["a"], m["b"]
    monkeypatch.setattr(workcopy_only, "STALE_WAIT_S", 0)
    real, calls = importer.import_scans, []

    class Stale(Exception):
        pass

    def flaky(*a_, **k):
        calls.append(1)
        if len(calls) == 1:                    # 第一次提交时撞上：这期间 b 推了同一个文件
            monkeypatch.setattr(importer, "import_scans", real)
            monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-b"))
            _add_event(db_, "evt_b_9", 9)
            push(conn, b, actor="b")
            monkeypatch.setattr(importer, "import_scans", flaky)
            monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
            raise Stale("库在你读取之后被别人写过")
        return real(*a_, **k)

    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
    monkeypatch.setattr(importer, "import_scans", flaky)
    _add_event(da, "evt_b_2", 2)
    with pytest.raises(StaleBase):
        workcopy_only.push_only(conn, a, ["feedback/events/"], actor="a")
    ids = {r["id"] for r in src.rows("events", "tws")}
    assert "evt_b_9" in ids and "evt_b_2" not in ids


def test_pull_only_bootstraps_fresh_workspace(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """全新工作区（只有 workspace.yaml）直接 pull --only 单个文件，不用先整库拉（12-06）；之后整体 push 被拒（部分副本）。"""
    from guji_manager.datastore.importer import import_commit
    from guji_manager.datastore.sqlsource import SqlSource
    from guji_manager.datastore.workcopy import data_dir, push, read_state
    from guji_manager.datastore.workcopy_only import PARTIAL_ONLY, pull_only
    files = _workspace(tmp_path)
    import_commit(conn, repo, _commit(repo, files, "c1"))
    cache = _Cache(tmp_path / "cache", {k[2:]: v for k, v in files.items()})
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-new"))
    d = tmp_path / "fresh"
    d.mkdir()
    (d / "workspace.yaml").write_bytes(files["W/workspace.yaml"])
    out = pull_only(SqlSource(conn), d, [EV], cache=cache)
    data = data_dir(d)
    assert out["written"] == 1 and (data / EV).is_file() and not (data / BOOK).exists()
    assert read_state(data)["exclude"] == [PARTIAL_ONLY]
    with pytest.raises(SystemExit, match="部分副本"):
        push(conn, d, actor="x")


def test_pull_only_corpus_fast_path_and_fallback(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """corpus 单个文件走 GET /v1/files（Worker 新接口）；接口报错（旧 Worker／413）回落原来的路。"""
    from guji_manager.datastore.scope import sha256
    from guji_manager.datastore import workcopy_only as wo
    from guji_manager.datastore.workcopy import read_state, data_dir
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-f"))
    d = tmp_path / "f"
    d.mkdir()
    (d / "workspace.yaml").write_text("id: tws\n")
    txt = "一二三\n"
    calls = []

    class Src:
        def _call(self, method, path, query=None, **kw):
            calls.append((method, path, query))
            return {"text": txt, "sha256": sha256(txt.encode()), "bytes": 10, "rev": 7}

    out = wo.pull_only(Src(), d, ["corpus/x/a.txt"])
    assert out["via"] == "GET /v1/files" and (data_dir(d) / "corpus/x/a.txt").read_text() == txt
    assert read_state(data_dir(d))["only_revs"] == {"corpus/x/a.txt": 7}
    assert calls == [("GET", "/v1/files", {"ws": "tws", "src_path": "corpus/x/a.txt"})]

    class Old:
        def _call(self, *a, **k):
            raise RuntimeError("404")
    assert wo._fast_corpus(Old(), "tws", ["corpus/x/a.txt"], {}) is None
    assert wo._fast_corpus(Src(), "tws", ["corpus/x/"], {}) is None       # 目录不走快路


U = "output/glyph_store/instance_u.jsonl"


def test_norm_only_allows_exactly_the_u_sidecar():
    from guji_manager.datastore.workcopy_only import U_SIDECAR, norm_only
    assert U_SIDECAR == U
    assert norm_only(["./" + U, BOOK]) == (BOOK, U)
    for bad in (U + ".bak", "output/glyph_store/meta.jsonl", "output/glyph_store/instances/v1.jsonl",
                "output/glyph_store/instance_u/", "output/glyph_store/x/instance_u.jsonl"):
        with pytest.raises(SystemExit):
            norm_only([bad])


@pytest.mark.parametrize("n", [3, 30000])     # 30000 行超过 1 MB，整文件走 R2（files.body_r2）
def test_push_only_u_sidecar_without_full_copy(repo, conn, tmp_path, monkeypatch, n):  # noqa: F811
    """空目录先 pull --only 这个文件（建起记录），放进旁车再 push --only：库里多这一个文件，别的不动。"""
    from guji_manager.datastore.sqlsource import SqlSource
    from guji_manager.datastore.workcopy import data_dir
    from guji_manager.datastore.workcopy_only import pull_only, push_only
    src, cache, _m = _two(repo, conn, tmp_path, monkeypatch)
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-c"))
    d = tmp_path / "c"
    d.mkdir()
    (d / "workspace.yaml").write_bytes((tmp_path / "a" / "workspace.yaml").read_bytes())
    (d / ".central.json").write_text('{"ws": "tws", "branch": "main"}')
    pull_only(src, d, [U], cache=cache)
    body = "".join(f'{{"instance_id": "v1:{i}:1:1", "u": {i}}}\n' for i in range(n)).encode()
    p = data_dir(d) / U
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)

    def counts():
        cur = conn.cursor()
        cur.execute("SELECT src_path, sha256 FROM source_files WHERE ws = %s", ("tws",))
        return dict(cur.fetchall())

    before = counts()
    out = push_only(conn, d, [U], actor="t")
    assert out["pushed"] == [U]
    after = counts()
    assert set(after) - set(before) == {U} and all(after[k] == v for k, v in before.items())
    cur = conn.cursor()
    cur.execute("SELECT kind, bytes, body_r2 FROM files WHERE ws = %s AND src_path = %s", ("tws", U))
    assert [tuple(r) for r in cur.fetchall()] == [("glyph_misc", len(body), int(n > 1000))]
    assert push_only(conn, d, [U], actor="t")["action"] == "nothing"
    if n < 1000:                                   # SqlSource 不取 R2 原文，读回只在小文件上核
        monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-a"))
        a = tmp_path / "a"
        pull_only(SqlSource(conn), a, [U], cache=cache)
        assert (data_dir(a) / U).read_bytes() == body


def test_verify_workspace_is_read_only_and_names_direct_writes(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    from guji_manager.datastore.materialize import MaterializeError
    from guji_manager.datastore.workcopy import pull, verify_workspace
    src, cache, m = _two(repo, conn, tmp_path, monkeypatch)
    ok = verify_workspace(src, "tws")
    assert ok["checked"] > 1 and ok["mismatch"] == [] and not ok["moved"]
    conn.execute("UPDATE books SET raw = %s WHERE ws = %s", ("id: vol03\nx: 9\n", "tws"))   # 绕过 db push 直接改行
    rev0 = src.status()
    bad = verify_workspace(src, "tws")
    assert [x["path"] for x in bad["mismatch"]] == [BOOK] and bad["mismatch"][0]["table"] == "books"
    assert verify_workspace(src, "tws", (EV,))["mismatch"] == []
    assert src.status() == rev0
    with pytest.raises(SystemExit):
        verify_workspace(src, "tws", ("books/none.yaml",))
    a, _da = m["a"]
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home-new"))
    with pytest.raises(MaterializeError, match="guji db verify --ws tws --only books/vol03.yaml"):
        pull(src, a, cache=cache)
