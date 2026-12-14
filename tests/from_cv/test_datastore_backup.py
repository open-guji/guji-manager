"""中心库备份与恢复演练（GUJI-611）：导出 → 恢复到另一个库 → 逐表行数与哈希一致；改一行就对不上。
库用本机 SQLite（`pg_fixtures`，建表同 D1）；经 Worker 存取那段用假的存储。"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

#: 事件行是存储层桩（缺 ts／target），放行推库事件模型校验（见 tests/conftest.py `_event_stub_files`）
EVENT_STUBS = True

from test_datastore_pg import _commit, conn, repo  # noqa: F401  (fixtures)
from test_datastore_pull import _line, _workspace



class _Store:
    """假的 /v1/backups。"""

    def __init__(self):
        self.objs: dict[tuple[str, str], bytes] = {}

    def put_backup(self, day, name, data, ct):
        self.objs[(day, name)] = data

    def list_backups(self):
        days = sorted({d for d, _ in self.objs})
        return [{"date": d, "files": sum(1 for k in self.objs if k[0] == d)} for d in days]

    def get_backup(self, day, name):
        if (day, name) not in self.objs:
            raise KeyError(name)
        return self.objs[(day, name)]

    def delete_backup(self, day):
        for k in [k for k in self.objs if k[0] == day]:
            del self.objs[k]


@pytest.fixture
def other():
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    c = Conn(SqliteBackend())
    try:
        yield c
    finally:
        c.close()


def test_backup_restore_roundtrip(repo, conn, other, tmp_path):  # noqa: F811
    from guji_manager.datastore import backup as B
    from guji_manager.datastore.importer import import_commit
    import_commit(conn, repo, _commit(repo, _workspace(tmp_path), "c1"))
    files, man = B.dump(conn, tmp_path / "dump")
    assert man["rev"] > 0 and man["tables"]["events"]["rows"] == 1 and man["consistent"]
    assert man["tables"]["glyph_instances"]["rows"] > 0

    st = _Store()
    B.upload(st, "2026-10-19", files, man)
    st.put_backup("2026-10-01", "x.jsonl.gz", b"", "")                # 没有清单＝不完整
    assert B.complete_dates(st) == ["2026-10-19"]
    files2, man2 = B.fetch(st, "2026-10-19")

    other.execute("CREATE TABLE junk (x int)")                      # 目标库原有的东西不碍事
    B.restore(other, files2, man2)
    res = B.check(other, man2)
    assert res["ok"], res
    cur = other.cursor()
    cur.execute("SELECT coalesce(max(rev), 0) FROM changes")
    assert cur.fetchone()[0] == man["rev"]
    assert other.heads() == (man["rev"], man["import_id"])            # 号码接着往下走，不撞号

    other.execute("UPDATE events SET raw = raw || ' '")
    assert not B.check(other, man2)["ok"]

    B.cleanup(files)
    assert not (tmp_path / "dump").exists()
    assert B.prune(st, 10, today=date(2026, 10, 20)) == ["2026-10-01"]
    assert [d["date"] for d in st.list_backups()] == ["2026-10-19"]


def test_backup_catches_up_with_concurrent_write(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """导出途中有人写入：只补被改的表、changes/imports 只补新行，结果要和写完后整导一致。"""
    from guji_manager.datastore import backup as B
    from guji_manager.datastore.importer import import_commit
    ws = _workspace(tmp_path)
    import_commit(conn, repo, _commit(repo, ws, "c1"))
    real, fired = B._iter_rows, []

    def hooked(cur, t, cols, after=-1):
        yield from real(cur, t, cols, after)
        if t == "workspaces" and not fired:                     # 第一轮导完最后一张表时，别人写了一次
            fired.append(1)
            more = {"W/feedback/events/b.jsonl": ws["W/feedback/events/b.jsonl"]
                    + (_line(id="evt_b_2", batch="b", seq=2, kind="confirm") + "\n").encode()}
            import_commit(conn, repo, _commit(repo, more, "c2"))

    monkeypatch.setattr(B, "_iter_rows", hooked)
    files, man = B.dump(conn, tmp_path / "a")
    monkeypatch.setattr(B, "_iter_rows", real)
    files2, man2 = B.dump(conn, tmp_path / "b")
    assert fired and man["rev"] == man2["rev"] > 0 and man["consistent"] and man["rounds"] == 2
    assert {t: (s["rows"], s["sha256"]) for t, s in man["tables"].items()} == \
           {t: (s["rows"], s["sha256"]) for t, s in man2["tables"].items()}


def test_backup_gives_up_rounds_but_finishes(repo, conn, tmp_path, monkeypatch):  # noqa: F811
    """库一直在被写：导满 MAX_ROUNDS 轮就收尾（不抛错、不 OOM），清单记 consistent: false；
    只追加表补导时截尾再接，行数与哈希仍和文件内容一致。"""
    import gzip
    from guji_manager.datastore import backup as B
    from guji_manager.datastore.importer import import_commit
    ws = _workspace(tmp_path)
    import_commit(conn, repo, _commit(repo, ws, "c1"))
    real, n = B._iter_rows, [0]

    def hooked(cur, t, cols, after=-1):
        yield from real(cur, t, cols, after)
        if t == "changes":                                      # 每轮都会补导 changes：每轮导完它都有人写一次
            n[0] += 1
            body = ws["W/feedback/events/b.jsonl"] + "".join(
                _line(id=f"evt_b_{k}", batch="b", seq=k, kind="confirm") + "\n" for k in range(2, n[0] + 2)).encode()
            import_commit(conn, repo, _commit(repo, {"W/feedback/events/b.jsonl": body}, f"c{n[0] + 1}"))

    monkeypatch.setattr(B, "MAX_ROUNDS", 2)
    monkeypatch.setattr(B, "_iter_rows", hooked)
    files, man = B.dump(conn, tmp_path / "d")
    assert not man["consistent"] and man["rounds"] == 2 and man["rev"] > man["rev_start"]
    for t, spec in man["tables"].items():
        lines = [x for x in gzip.decompress(files[spec["file"]].read_bytes()).split(b"\n") if x]
        assert B._digest_rows(lines) == (spec["rows"], spec["sha256"]), t
