import hashlib

import pytest

from guji_manager.jobs import stroke_push as SP


def _setup(tmp_path, content=b'{"p":1}\n{"p":2}\n', name="27"):
    d = tmp_path / "data" / "corpus" / "stroke_moves"
    d.mkdir(parents=True)
    (d / f"{name}.jsonl").write_bytes(content)
    return tmp_path / "data", hashlib.sha256(content).hexdigest()


def test_no_table_does_nothing(tmp_path):
    (tmp_path / "data").mkdir()
    assert SP.run(tmp_path / "data", "27", lambda r: None, lambda r: 0, lambda *a, **k: None, lambda r: None)["status"] == "none"


def test_push_new_table_and_readback(tmp_path):
    data, sha = _setup(tmp_path)
    db = {}
    msgs = []

    def push(rel):
        db[rel] = sha
        return 0
    res = SP.run(data, "27", lambda r: db.get(r), push, lambda m, **k: msgs.append(m), lambda r: None)
    assert res["status"] == "pushed" and res["lines"] == 2 and db
    assert any("读回一致" in m for m in msgs)


def test_same_in_db_not_pushed(tmp_path):
    data, sha = _setup(tmp_path)
    called = []
    res = SP.run(data, "27", lambda r: sha, lambda r: called.append(r) or 0, lambda *a, **k: None, lambda r: None)
    assert res["status"] == "same" and not called


def test_db_differs_and_not_derived_is_conflict_not_overwritten(tmp_path):
    data, sha = _setup(tmp_path)
    called, msgs = [], []
    res = SP.run(data, "27", lambda r: "f" * 64, lambda r: called.append(r) or 0, lambda m, **k: msgs.append((m, k)), lambda r: "0" * 64)
    assert res["status"] == "conflict" and not called
    assert "不覆盖" in msgs[0][0] and msgs[0][1].get("level") == "warn"


def test_db_differs_but_local_derived_from_db_is_update(tmp_path):
    data, sha = _setup(tmp_path)
    db = {"corpus/stroke_moves/27.jsonl": "a" * 64}

    def push(rel):
        db[rel] = sha
        return 0
    res = SP.run(data, "27", lambda r: db.get(r), push, lambda *a, **k: None, lambda r: "a" * 64)
    assert res["status"] == "pushed"


def test_push_failure_and_readback_mismatch_raise(tmp_path):
    data, sha = _setup(tmp_path)
    with pytest.raises(RuntimeError, match="失败"):
        SP.run(data, "27", lambda r: None, lambda r: 1, lambda *a, **k: None, lambda r: None)
    with pytest.raises(RuntimeError, match="读回不一致"):
        SP.run(data, "27", lambda r: None, lambda r: 0, lambda *a, **k: None, lambda r: None)       # 推完库里还是没有


def test_padded_book_names_found(tmp_path):
    data, sha = _setup(tmp_path, name="06")
    res = SP.run(data, "6", lambda r: sha, lambda r: 0, lambda *a, **k: None, lambda r: None)
    assert res["rel"].endswith("/06.jsonl") and res["status"] == "same"
