"""source_files.raw 是整文件 sha 指纹不是正文：钉子账「只许追加」检查要按 tbl 取正文并核 sha，取不到就拒推。"""
import hashlib
import json

from guji_manager.datastore import workcopy_only as W


class FakeBackend:
    def __init__(self, bodies):
        self.bodies = bodies

    def get_body(self, sha):
        return self.bodies[sha]


class FakeCur:
    def __init__(self, sf, files=None, chunks=None, bodies=None):
        self.sf, self.files, self.chunks = sf, files or {}, chunks or {}
        self.conn = type("C", (), {"backend": FakeBackend(bodies or {})})()
        self._r = []

    def execute(self, sql, params=()):
        rel = params[-1]
        if "FROM source_files" in sql:
            self._r = [self.sf[rel]] if rel in self.sf else []
        elif "FROM files" in sql:
            self._r = self.files.get(rel, [])
        elif "FROM file_chunks" in sql:
            self._r = [(c,) for c in self.chunks.get(rel, [])]

    def fetchone(self):
        return self._r[0] if self._r else None

    def fetchall(self):
        return self._r


def _sha(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


REL = "config/corpus-pack/pins/01.json"
OLD = json.dumps({"rows": [{"n": 1}, {"n": 2}]}, indent=1) + "\n"


def _push(tmp, rows):
    p = tmp / REL
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"rows": rows}, indent=1) + "\n", encoding="utf-8")
    return tmp


def test_whole_file_text_found_and_append_ok(tmp_path):
    cur = FakeCur({REL: ("files", _sha(OLD))}, files={REL: [(OLD, 0)]})
    assert W.central_file_text(cur, "w", REL) == (OLD, "")
    assert W.pins_append_only(cur, "w", _push(tmp_path, [{"n": 1}, {"n": 2}, {"n": 3}]), [REL]) == []


def test_old_row_changed_is_refused(tmp_path):
    cur = FakeCur({REL: ("files", _sha(OLD))}, files={REL: [(OLD, 0)]})
    bad = W.pins_append_only(cur, "w", _push(tmp_path, [{"n": 1, "x": 9}, {"n": 2}]), [REL])
    assert bad and "旧行有改动" in bad[0]


def test_body_in_r2_is_fetched_by_sha(tmp_path):
    cur = FakeCur({REL: ("files", _sha(OLD))}, files={REL: [("", 1)]}, bodies={_sha(OLD): OLD})
    assert W.central_file_text(cur, "w", REL)[0] == OLD


def test_sha_mismatch_refuses_push(tmp_path):
    cur = FakeCur({REL: ("files", "0" * 64)}, files={REL: [(OLD, 0)]})
    text, why = W.central_file_text(cur, "w", REL)
    assert text is None and "sha256" in why
    bad = W.pins_append_only(cur, "w", _push(tmp_path, [{"n": 1}, {"n": 2}]), [REL])
    assert bad and "拒推" in bad[0]


def test_new_vol_ledger_not_in_central_passes(tmp_path):
    assert W.pins_append_only(FakeCur({}), "w", _push(tmp_path, [{"n": 1}]), [REL]) == []


def test_unfetchable_table_refuses(tmp_path):
    cur = FakeCur({REL: ("some_line_table", _sha(OLD))})
    bad = W.pins_append_only(cur, "w", _push(tmp_path, [{"n": 1}, {"n": 2}]), [REL])
    assert bad and "拒推" in bad[0]
