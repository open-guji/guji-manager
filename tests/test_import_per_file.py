"""import_scans 按文件同批（CV0 12-01）：一个文件的数据行和它的登记同组，组按文件顺次提交。"""
from guji_manager.datastore import importer as I
from guji_manager.datastore.scope import Row


def _r(tbl, path, i, raw="x"):
    return Row(tbl=tbl, key=(path, i), cols={}, raw=raw, src_path=path, src_line=i)


def test_groups_pair_rows_with_registration(monkeypatch):
    monkeypatch.setattr(I, "PIECE_BYTES", 2000)
    ev = I.Plan(updates=[_r("events", "a.jsonl", i, "y" * 300) for i in range(8)] + [_r("events", "b.jsonl", 0)])
    sf = I.Plan(updates=[_r("source_files", "a.jsonl", 0), _r("source_files", "b.jsonl", 0), _r("source_files", "c.jsonl", 0)])
    ws = I.Plan(updates=[_r("workspaces", "workspace.yaml", 0)])
    pf = I._per_file_groups([("w", "workspaces", ws, []), ("w", "events", ev, []), ("w", "source_files", sf, [])])
    assert ("w", "workspaces") not in pf.tables                              # 外键父表照旧先写
    flat = [[(k[1], r.src_path) for k, part in g for r in part] for g in pf.groups]
    # a 的数据分了几段，登记跟在 a 最后一段；b 的数据和登记同一组；只登记变的 c 在最后
    a_groups = [g for g in flat if any(p == "a.jsonl" for _, p in g)]
    assert len(a_groups) > 1 and ("source_files", "a.jsonl") in a_groups[-1]
    assert all(("source_files", "a.jsonl") not in g for g in a_groups[:-1])
    assert ("events", "b.jsonl") in flat[len(a_groups)] and ("source_files", "b.jsonl") in flat[len(a_groups)]
    assert flat[-1] == [("source_files", "c.jsonl")]


def test_bulk_falls_back():
    bulk = I.Plan(inserts=[_r("events", "a.jsonl", i) for i in range(I.BULK_MIN_ROWS)])
    assert I._per_file_groups([("w", "events", bulk, [])]) is None


class _Cur:
    def __init__(self, db):
        self.db, self.rows = db, []

    def execute(self, sql, params=()):
        self.rows = [(p, self.db["reg"][p]) for p in params[1] if p in self.db["reg"]]

    def fetchall(self):
        return self.rows


class _Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self):
        return _Cur(self.db)


def _scan():
    from types import SimpleNamespace as NS
    rows = [Row(tbl="source_files", key=(f"books/{n}.yaml",), cols={"sha256": f"new{n}"}, raw="", src_path=f"books/{n}.yaml",
                src_line=0) for n in (1, 2)]
    return NS(ws="w", rows=rows)


def test_registration_gaps_found_and_healed(monkeypatch):
    """只推册 yaml：行写了、登记没跟上 → 推完核出来，补导一次后齐了（12-27 脉经 #32036／#32037 拉不下来）。"""
    db = {"reg": {"books/1.yaml": "old1", "books/2.yaml": "new2"}}
    sc = _scan()
    assert I.registration_gaps(_Conn(db), [sc]) == ["books/1.yaml"]
    calls = []

    def fake(conn, scans, **kw):
        calls.append(kw["label"])
        if len(calls) == 2:
            db["reg"]["books/1.yaml"] = "new1"          # 补导把登记写上
        return I.ImportReport(commit="x", dry_run=False)
    monkeypatch.setattr(I, "_import_scans", fake)
    I.import_scans(_Conn(db), [sc], label="push:w@1")
    assert calls == ["push:w@1", "push:w@1+reg"]


def test_registration_gap_still_open_raises(monkeypatch):
    import pytest
    db = {"reg": {"books/1.yaml": "old1", "books/2.yaml": "new2"}}
    monkeypatch.setattr(I, "_import_scans", lambda *a, **k: I.ImportReport(commit="x", dry_run=False))
    with pytest.raises(RuntimeError, match="登记"):
        I.import_scans(_Conn(db), [_scan()], label="push:w@1")
    I.import_scans(_Conn(db), [_scan()], label="p", dry_run=True)         # 干跑不核


def test_parent_rows_and_their_registration_share_one_group(monkeypatch):
    """books 行和它所在 yaml 的登记（source_files）同一组：要么全成要么全不成（GM2 12-28）；已收进组的登记行不再单独写。"""
    bk = I.Plan(updates=[_r("books", "books/1.yaml", 0), _r("books", "books/2.yaml", 0)])
    sf = I.Plan(updates=[_r("source_files", "books/1.yaml", 0), _r("source_files", "books/2.yaml", 0), _r("source_files", "other.jsonl", 0)])
    ev = I.Plan(updates=[_r("events", "other.jsonl", 0)])
    plans = [("w", "books", bk, []), ("w", "events", ev, []), ("w", "source_files", sf, [])]
    pg, consumed = I._parent_groups(plans)
    gs = pg[("w", "books")]
    assert len(gs) == 2 and all([k[1] for k, _ in g] == ["books", "source_files"] for g in gs)
    assert {r.src_path for g in gs for k, part in g if k[1] == "source_files" for r in part} == {"books/1.yaml", "books/2.yaml"}
    assert len(consumed[("w", "source_files")]) == 2
    pf = I._per_file_groups(plans, consumed)           # other.jsonl 的登记仍按文件同批，books 的登记不再出现第二次
    flat = [(k[1], r.src_path) for g in pf.groups for k, part in g for r in part]
    assert flat.count(("source_files", "books/1.yaml")) == 0 and ("source_files", "other.jsonl") in flat


def test_parent_registration_too_big_falls_back(monkeypatch):
    monkeypatch.setattr(I, "PIECE_BYTES", 500)
    bk = I.Plan(updates=[_r("books", "books/1.yaml", 0, "y" * 400)])
    sf = I.Plan(updates=[_r("source_files", "books/1.yaml", 0)])
    pg, consumed = I._parent_groups([("w", "books", bk, []), ("w", "source_files", sf, [])])
    assert pg == {} and consumed == {}                 # 装不下一段：照旧，推完靠 registration_gaps 补


def test_only_books_yaml_changed_still_paired():
    bk = I.Plan(updates=[_r("books", "books/1.yaml", 0)])
    sf = I.Plan(updates=[_r("source_files", "books/1.yaml", 0)])
    pg, consumed = I._parent_groups([("w", "books", bk, []), ("w", "source_files", sf, [])])
    assert len(pg[("w", "books")]) == 1 and consumed[("w", "source_files")]


def test_parent_pairing_skipped_when_too_many_statements(monkeypatch):
    """字节没超、但语句数估计超过 d1conn 单批语句上限一半：不配对（归 unpaired，由每日检查兜底）。"""
    from guji_manager.datastore import d1conn
    monkeypatch.setattr(d1conn, "CHUNK_STMTS", 8)
    bk = I.Plan(updates=[_r("books", "books/1.yaml", 0)])
    sf = I.Plan(updates=[_r("source_files", "books/1.yaml", 0)])
    pg, consumed = I._parent_groups([("w", "books", bk, []), ("w", "source_files", sf, [])])
    assert pg == {} and consumed == {}
