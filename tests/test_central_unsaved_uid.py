import json

from guji_manager.jobs import runner as R


def _setup(tmp_path, rows):
    ws = tmp_path / "ws"
    data = tmp_path / "data"
    (ws).mkdir()
    (ws / ".central.json").write_text(json.dumps({"ws": "w9"}), encoding="utf-8")
    f = data / "feedback" / "uid" / "24.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return ws, data


def test_uid_leftover_by_executor_is_not_unsaved(tmp_path, monkeypatch):
    ws, data = _setup(tmp_path, [{"id": "a", "by": "cc-B-33"}, {"id": "b", "by": "cc-B-33"}])
    monkeypatch.setattr("guji_manager.char_track._http_query", lambda sql, params=None: [["a"]])
    assert R._uid_leftover_only(ws, data, ["feedback/uid/24.jsonl"]) is True


def test_uid_row_by_someone_else_still_unsaved(tmp_path, monkeypatch):
    ws, data = _setup(tmp_path, [{"id": "a", "by": "cc-B-33"}, {"id": "b", "by": "alice"}])
    monkeypatch.setattr("guji_manager.char_track._http_query", lambda sql, params=None: [["a"]])
    assert R._uid_leftover_only(ws, data, ["feedback/uid/24.jsonl"]) is False


def test_other_dirty_files_or_read_failure_still_unsaved(tmp_path, monkeypatch):
    ws, data = _setup(tmp_path, [{"id": "a", "by": "cc-B-33"}])
    assert R._uid_leftover_only(ws, data, ["feedback/uid/24.jsonl", "books/24.yaml"]) is False
    def boom(sql, params=None):
        raise OSError("x")
    monkeypatch.setattr("guji_manager.char_track._http_query", boom)
    assert R._uid_leftover_only(ws, data, ["feedback/uid/24.jsonl"]) is False


def test_empty_copy_dir_is_clean(tmp_path, monkeypatch):
    ws = tmp_path / "w"
    ws.mkdir()
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.setattr("guji_manager.datastore.workcopy.data_dir", lambda w: d)
    monkeypatch.setattr("guji_manager.datastore.workcopy.read_state", lambda x: None)
    assert R._central_unsaved(ws) is None
    (d / "x").write_text("1")
    assert "判不清" in (R._central_unsaved(ws) or "")


def test_jobs_cache_dir_split_by_book_id():
    a = R.jobs_cache_dir({"book": "001", "ws_glob": "98y4ks162q-*"})
    b = R.jobs_cache_dir({"book": "001", "ws_glob": "995ejelvk0-*"})
    assert a != b and a.name == "98y4ks162q" and b.name == "995ejelvk0" and a.parent == b.parent
    assert R.jobs_cache_dir({}).name == "guji-jobs-cache"      # 没带书：仍用根目录


def test_drop_legacy_cache_vols(tmp_path):
    (tmp_path / "001").mkdir()
    (tmp_path / "vol12").mkdir()
    (tmp_path / "98y4ks162q" / "001").mkdir(parents=True)
    (tmp_path / "_judge").mkdir()
    assert R.drop_legacy_cache_vols(tmp_path) == 2
    assert not (tmp_path / "001").exists() and (tmp_path / "98y4ks162q" / "001").is_dir() and (tmp_path / "_judge").is_dir()


def test_jobs_cache_dir_experiment_gets_own_dir():
    """试跑／实验钉（book_overrides、pin_args、params、glyph_diff、book_code 非空）自动用独立缓存目录；常规单不变；同一实验同目录、不同实验不同目录。"""
    base = {"book": "001", "ws_glob": "995ejelvk0-*"}
    normal = R.jobs_cache_dir(base)
    a = R.jobs_cache_dir({**base, "book_overrides": {"glyph_pin": 5}})
    b = R.jobs_cache_dir({**base, "book_overrides": {"glyph_pin": 6}})
    assert a != normal and a.parent == normal and a.name.startswith("exp-")
    assert a != b
    assert R.jobs_cache_dir({**base, "book_overrides": {"glyph_pin": 5}}) == a
    assert R.jobs_cache_dir({**base, "book_overrides": {}, "pin_args": None}) == normal
    assert R.jobs_cache_dir({"book_overrides": {"glyph_pin": 5}}).name == "guji-jobs-cache"      # 没带书：仍用根目录
