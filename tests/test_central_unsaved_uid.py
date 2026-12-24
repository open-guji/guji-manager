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


def test_warm_blocks_parse():
    assert R.warm_blocks("p1 0 个字块，0s\np2 0 个字块，0s") == 0
    assert R.warm_blocks("176 页，38177 个字块，0 页失败") == 38177
    assert R.warm_blocks("没有可识别输出") is None
