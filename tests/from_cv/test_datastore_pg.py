"""中心库导入 → 核对 → 重跑幂等 → 增量 → 删除护栏，在真 Postgres 上走一遍。

需要一个可随便建删 schema 的 Postgres：环境变量 ``GUJI_TEST_PG_DSN``（不给就跳过）。
每条测试在自己的临时 schema 里跑，跑完删掉；工作区是测试当场 ``git init`` 造的小仓。
"""

from __future__ import annotations

import json
import os
import subprocess
import uuid

import pytest

#: 事件行是存储层桩（缺 ts／target），放行推库事件模型校验（见 tests/conftest.py `_event_stub_files`）
EVENT_STUBS = True

DSN = "sqlite"      # 2026-11-18 中心库迁 D1：库换成本机 SQLite（建表同 D1）


def _line(**kw) -> str:
    return json.dumps(kw, ensure_ascii=False, sort_keys=True)


def _git(repo, *args) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _commit(repo, files: dict[str, bytes | None], msg: str) -> str:
    for rel, data in files.items():
        p = repo / rel
        if data is None:
            p.unlink()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "ws-repo"
    r.mkdir()
    _git(r, "init", "-q")
    return r


@pytest.fixture
def conn():
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    c = Conn(SqliteBackend())
    try:
        yield c
    finally:
        c.close()


def _base() -> dict[str, bytes]:
    ev = lambda i, v: _line(id=f"evt_b_{i}", batch="b", seq=i, kind="confirm", actor="user",
                            payload={"v": v}, target={"book": "vol03"}, ts="t")
    inst = _line(instance_id="v2:vol03:1:1:1", source_id="v2", page="1", col=1, idx=1,
                 label="曰", semantic="曰", updated_at="t")
    return {
        "W/workspace.yaml": b"id: tws\n",
        "W/books/vol03.yaml": "id: vol03\ntitle: 卷三\n".encode(),
        "W/feedback/events/b.jsonl": (ev(1, "師") + "\n" + ev(2, "所") + "\n").encode(),
        "W/feedback/consumed/glyphdb_admit.jsonl": (
            (_line(event="evt_b_1", ts="t", note="b") + "\n") * 2).encode(),
        "W/feedback/lists/x.txt": b"vol03:1:1:1\n",
        "W/output/glyph_store/glyphs.jsonl": (_line(
            edition_tag="e", char="曰", status="sparse", n_confirmed=1, updated_at="t") + "\n"
        ).encode(),
        "W/output/glyph_store/approx_clears.jsonl": b"",
        "W/output/glyph_store/instances/v2.jsonl": (inst + "\n").encode(),
        "W/output/glyph_store/patches/v2_vol03_1_1_1.png": b"\x89PNG one",
        "W/other/page.png": b"out of scope, never read",
    }


def test_import_verify_rerun_increment_and_guard(repo, conn):
    from guji_manager.datastore.importer import DeleteRefused, import_commit
    from guji_manager.datastore.verify import verify_commit

    c1 = _commit(repo, _base(), "c1")
    rep = import_commit(conn, repo, c1)
    assert rep.per_table["events"]["insert"] == 2
    assert rep.per_table["consumed"]["insert"] == 2          # 整行重复也两行都留
    assert rep.rev_to > rep.rev_from == 0
    v = verify_commit(conn, repo, c1)
    assert v["ok"], v
    assert conn.execute("SELECT patch_sha IS NOT NULL FROM glyph_instances").fetchone()[0]

    # 同一提交重跑：0 写入，rev 不动
    rep2 = import_commit(conn, repo, c1)
    assert rep2.rev_to == rep2.rev_from == rep.rev_to
    assert sum(w["changes"] for w in rep2.per_ws.values()) == 0

    # 增量：追加一条事件、改一个字形、换一张图
    files = _base()
    files["W/feedback/events/b.jsonl"] += (_line(
        id="evt_b_3", batch="b", seq=3, kind="confirm", actor="user", payload={"v": "別"},
        target={"book": "vol03"}, ts="t") + "\n").encode()
    files["W/output/glyph_store/glyphs.jsonl"] = (_line(
        edition_tag="e", char="師", status="sparse", n_confirmed=1, updated_at="u") + "\n").encode()
    files["W/output/glyph_store/patches/v2_vol03_1_1_1.png"] = b"\x89PNG two"
    c2 = _commit(repo, files, "c2")
    rep3 = import_commit(conn, repo, c2)
    assert rep3.per_table["events"]["insert"] == 1
    assert rep3.per_table["glyphs"]["insert"] == 1 and rep3.per_table["glyphs"]["delete"] == 1
    assert rep3.per_table["glyph_instances"]["update"] == 1   # 实例行没变、只换了图也算变更
    assert verify_commit(conn, repo, c2)["ok"]
    n_changes = conn.execute("SELECT count(*) FROM changes").fetchone()[0]
    assert n_changes == rep3.rev_to

    # 拿旧提交回灌：events 少了一行 → 拒绝，库不动
    with pytest.raises(DeleteRefused):
        import_commit(conn, repo, c1)
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 3


def test_verify_catches_tampered_rows(repo, conn):
    from guji_manager.datastore.importer import import_commit
    from guji_manager.datastore.verify import verify_commit

    c1 = _commit(repo, _base(), "c1")
    import_commit(conn, repo, c1)
    conn.execute("UPDATE events SET raw = raw || ' ' WHERE id = 'evt_b_2'")
    conn.execute("DELETE FROM consumed WHERE src_line = 1")
    mism = verify_commit(conn, repo, c1)["workspaces"]["tws"]["mismatches"]
    joined = "\n".join(mism)
    assert "feedback/events/b.jsonl" in joined
    assert "feedback/consumed/glyphdb_admit.jsonl" in joined


def test_first_import_logs_one_change_per_table(repo, conn, monkeypatch):
    from guji_manager.datastore import importer
    from guji_manager.datastore.verify import verify_commit

    monkeypatch.setattr(importer, "BULK_MIN_ROWS", 2)
    c1 = _commit(repo, _base(), "c1")
    importer.import_commit(conn, repo, c1)
    n = conn.execute("SELECT count(*) FROM changes WHERE tbl = 'events'").fetchone()[0]
    revs = conn.execute("SELECT count(DISTINCT rev) FROM events").fetchone()[0]
    assert (n, revs) == (1, 1)
    assert conn.execute("SELECT pk FROM changes WHERE tbl = 'events'").fetchone()[0] == {
        "bulk_rows": 2}
    assert verify_commit(conn, repo, c1)["ok"]
    # 之后的增量仍逐行记
    files = _base()
    files["W/feedback/events/b.jsonl"] += (_line(id="evt_b_3", batch="b", seq=3) + "\n").encode()
    c2 = _commit(repo, files, "c2")
    importer.import_commit(conn, repo, c2)
    assert conn.execute("SELECT count(*) FROM changes WHERE tbl = 'events'").fetchone()[0] == 2


def test_import_only_paths_touches_just_those_files(repo, conn):
    """``only_paths``：只差分点名的文件；扫描里没带的文件（如字形库、别的批次）库里原样不动。"""
    from guji_manager.datastore.importer import import_commit, import_scans
    from guji_manager.datastore.scope import scan_files
    from guji_manager.datastore.verify import verify_commit

    files = _base()
    files["W/feedback/events/c.jsonl"] = (_line(id="evt_c_1", batch="c", seq=1, kind="confirm", actor="user",
                                                payload={"v": "x"}, target={"book": "vol03"}, ts="t") + "\n").encode()
    c1 = _commit(repo, files, "c1")
    import_commit(conn, repo, c1)
    # 只带 workspace.yaml 和改过的 b.jsonl、consumed：别的文件都不在扫描里
    new_b = files["W/feedback/events/b.jsonl"].replace(b"evt_b_2", b"evt_b_000002")
    sc = scan_files([("workspace.yaml", lambda: b"id: tws\n"),
                     ("feedback/events/b.jsonl", lambda: new_b),
                     ("feedback/consumed/glyphdb_admit.jsonl",
                      lambda: (_line(event="evt_b_000001", ts="t", note="b") + "\n").encode())], "W")
    rep = import_scans(conn, [sc], label="t", allow_delete=True,
                       only_paths={"feedback/events/b.jsonl", "feedback/consumed/glyphdb_admit.jsonl"})
    assert rep.per_table["events"] == {"rows": 2, "insert": 1, "update": 0, "delete": 1, "moved": 0}
    assert rep.per_table["consumed"]["delete"] == 1 and rep.per_table["consumed"]["update"] == 1
    assert sum(v.get("delete", 0) for t, v in rep.per_table.items() if t not in ("events", "consumed")) == 0
    ids = {r[0] for r in conn.execute("SELECT id FROM events")}
    assert ids == {"evt_b_1", "evt_b_000002", "evt_c_1"}
    assert conn.execute("SELECT count(*) FROM glyph_instances").fetchone()[0] == 1
    files["W/feedback/events/b.jsonl"] = new_b
    files["W/feedback/consumed/glyphdb_admit.jsonl"] = (_line(event="evt_b_000001", ts="t", note="b") + "\n").encode()
    c2 = _commit(repo, files, "c2")
    assert verify_commit(conn, repo, c2)["ok"]               # 库里拼回来就是改后的提交


def test_branch_copy_keeps_revs(repo, conn):  # noqa: F811
    """D1 开实验分支是空库：按工作区从 main 复制，rev／import_id 原样，复制后核对通过。"""
    from guji_manager.datastore.branchcopy import copy_workspaces
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    from guji_manager.datastore.importer import import_commit
    from guji_manager.datastore.verify import verify_commit
    c1 = _commit(repo, _base(), "c1")
    import_commit(conn, repo, c1)
    exp = Conn(SqliteBackend())
    st = copy_workspaces(conn, exp, ["tws"], with_changes=True)
    assert st["events"] == 2 and st["changes"] > 0 and st["imports"] == 1
    assert exp.heads() == conn.heads()
    assert verify_commit(exp, repo, c1)["ok"]


def test_branch_copy_skips_cols_only_on_main(repo, conn):  # noqa: F811
    """main 上多出的旧列（线上 events.payload_old）新分支没有：只复制两边都有的列，不整批失败。"""
    from guji_manager.datastore.branchcopy import copy_workspaces
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, _base(), "c1")
    import_commit(conn, repo, c1)
    with conn.transaction():
        conn.cursor().execute("ALTER TABLE events ADD COLUMN payload_old TEXT")
        conn.cursor().execute("CREATE TABLE only_on_main (ws TEXT, x TEXT)")
    exp = Conn(SqliteBackend())
    st = copy_workspaces(conn, exp, ["tws"], with_changes=True)
    assert st["events"] == 2 and exp.heads() == conn.heads()


def test_push_readback_catches_silent_drop(repo, conn, monkeypatch):
    """推完读回（Book 12-02）：后端把写静默吞掉（撞 Stale 却没报错）时，导入要抛 PushNotLanded，不能当推成。"""
    from guji_manager.datastore import importer
    c1 = _commit(repo, _base(), "c1")
    rep = importer.import_commit(conn, repo, c1)                 # 正常推：读回通过
    assert rep.rev_to > rep.rev_from
    files = _base()
    files["W/feedback/lists/x.txt"] = b"vol03:1:1:2\n"
    c2 = _commit(repo, files, "c2")
    real = conn.backend.batch

    def drop(stmts, guard=None):                                 # 只吞写、照回库版本
        return [([], [], 0) for _ in stmts], conn.backend.heads()
    monkeypatch.setattr(conn.backend, "batch", drop)
    with pytest.raises(importer.PushNotLanded):
        importer.import_commit(conn, repo, c2)
    monkeypatch.setattr(conn.backend, "batch", real)


def test_branch_copy_default_no_changes_keeps_heads(repo, conn):  # noqa: F811
    """缺省不复制 changes 历史：占位记录让库版本对齐 main，行照复制；占位 pk 是 bulk_rows（本机副本整拉）。"""
    from guji_manager.datastore.branchcopy import copy_workspaces
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, _base(), "c1")
    import_commit(conn, repo, c1)
    exp = Conn(SqliteBackend())
    st = copy_workspaces(conn, exp, ["tws"])
    assert st["events"] == 2 and st["changes"] == 0
    assert exp.heads()[0] == conn.heads()[0]
    cur = exp.cursor()
    cur.execute("SELECT count(*), min(tbl), min(pk) FROM changes")
    n, tbl, pk = cur.fetchone()
    assert (n, tbl) == (1, "_branch_copy") and "bulk_rows" in pk


def test_branch_copy_reuse_only_diff(repo, conn):  # noqa: F811
    from guji_manager.datastore.branchcopy import copy_workspaces
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, _base(), "c1")
    import_commit(conn, repo, c1)
    exp = Conn(SqliteBackend())
    copy_workspaces(conn, exp, ["tws"])
    files = _base()
    files["W/feedback/lists/x.txt"] = b"vol03:1:1:2\n"
    c2 = _commit(repo, files, "c2")
    import_commit(conn, repo, c2)
    st = copy_workspaces(conn, exp, ["tws"], reuse=True)
    assert st["reused"] and st["to_rev"] == conn.heads()[0]
    assert exp.heads()[0] == conn.heads()[0]
    cur = exp.cursor(); cur.execute("SELECT count(*) FROM events"); a = cur.fetchone()[0]
    cur = conn.cursor(); cur.execute("SELECT count(*) FROM events WHERE ws = 'tws'"); b = cur.fetchone()[0]
    assert a == b
    assert copy_workspaces(conn, exp, ["tws"], reuse=True)["to_rev"] == conn.heads()[0]   # 再补一次无差异


def test_branch_copy_reuse_refuses_after_push(repo, conn):  # noqa: F811
    import pytest
    from guji_manager.datastore.branchcopy import copy_workspaces
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, _base(), "c1")
    import_commit(conn, repo, c1)
    exp = Conn(SqliteBackend())
    copy_workspaces(conn, exp, ["tws"])
    files = _base()
    files["W/feedback/lists/x.txt"] = b"vol03:1:1:2\n"
    import_commit(exp, repo, _commit(repo, files, "c2"))
    with pytest.raises(SystemExit):
        copy_workspaces(conn, exp, ["tws"], reuse=True)
