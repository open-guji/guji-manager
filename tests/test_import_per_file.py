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
