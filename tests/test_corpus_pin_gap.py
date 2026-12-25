import json

from guji_manager.datastore.workcopy_only import corpus_pin_gaps


class Cur:
    """库里钉子账的真实存法：source_files 登记 (tbl, sha256)，正文在 files 表（source_files.raw 只是 sha 指纹）。"""

    def __init__(self, raw):
        self.raw = raw
        self._r = []

    def execute(self, sql, args=()):
        import hashlib
        if self.raw is None:
            self._r = []
        elif "FROM source_files" in sql:
            self._r = [("files", hashlib.sha256(self.raw.encode("utf-8")).hexdigest())]
        elif "FROM files" in sql:
            self._r = [(self.raw, 0)]

    def fetchone(self):
        return self._r[0] if self._r else None

    def fetchall(self):
        return self._r


def _ws(tmp_path, corpus=7, dev=False):
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "5.yaml").write_text(f"corpus: {corpus}\n" + ("corpus_dev: true\n" if dev else ""), encoding="utf-8")
    return tmp_path


def test_gap_reported_when_central_ledger_lacks_row(tmp_path):
    d = _ws(tmp_path)
    cur = Cur(json.dumps({"rows": [{"n": 6, "global": 42, "book": 2}]}))
    out = corpus_pin_gaps(cur, "ws", d, ["books/5.yaml"])
    assert len(out) == 1 and "corpus: 7" in out[0]


def test_ok_when_row_present_or_dev_or_no_ledger(tmp_path):
    d = _ws(tmp_path)
    assert corpus_pin_gaps(Cur(json.dumps({"rows": [{"n": 7}]})), "ws", d, ["books/5.yaml"]) == []
    assert corpus_pin_gaps(Cur(None), "ws", d, ["books/5.yaml"]) == []
    d2 = _ws(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, dev=True)
    assert corpus_pin_gaps(Cur(json.dumps({"rows": [{"n": 6}]})), "ws", d2, ["books/5.yaml"]) == []


def test_local_ledger_pushed_together_counts(tmp_path):
    d = _ws(tmp_path)
    (d / "config" / "corpus-pack" / "pins").mkdir(parents=True)
    (d / "config/corpus-pack/pins/5.json").write_text(json.dumps({"rows": [{"n": 7}]}), encoding="utf-8")
    cur = Cur(json.dumps({"rows": [{"n": 6}]}))
    assert corpus_pin_gaps(cur, "ws", d, ["books/5.yaml", "config/corpus-pack/pins/5.json"]) == []


def test_pins_only_allowed_and_append_only(tmp_path):
    from guji_manager.datastore.workcopy_only import norm_only, pins_append_only
    assert norm_only(["config/corpus-pack/pins/5.json"]) == ("config/corpus-pack/pins/5.json",)
    import pytest
    with pytest.raises(SystemExit):
        norm_only(["config/corpus-pack/v43/manifest.json"])
    rel = "config/corpus-pack/pins/5.json"
    (tmp_path / "config/corpus-pack/pins").mkdir(parents=True)
    old = [{"n": 6, "global": 42}]
    (tmp_path / rel).write_text(json.dumps({"rows": old + [{"n": 7, "global": 43}]}), encoding="utf-8")
    assert pins_append_only(Cur(json.dumps({"rows": old})), "ws", tmp_path, [rel]) == []
    (tmp_path / rel).write_text(json.dumps({"rows": [{"n": 6, "global": 41}, {"n": 7}]}), encoding="utf-8")
    assert len(pins_append_only(Cur(json.dumps({"rows": old})), "ws", tmp_path, [rel])) == 1
