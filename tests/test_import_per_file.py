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
