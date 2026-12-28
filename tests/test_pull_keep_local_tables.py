from pathlib import Path

from guji_manager.datastore import workcopy as W


def _bk(tmp_path):
    bk = tmp_path / ".ws.pull-backup-1"
    f = bk / "corpus/stroke_moves/03.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text('{"page":1}\n', encoding="utf-8")
    other = bk / "feedback/uid/03.jsonl"
    other.parent.mkdir(parents=True)
    other.write_text("x\n", encoding="utf-8")
    return bk


def test_restore_puts_back_table_not_in_db(tmp_path):
    bk, data = _bk(tmp_path), tmp_path / "data"
    data.mkdir()
    back = W._restore_local_only(bk, data, base={})
    assert back == ["corpus/stroke_moves/03.jsonl"]
    assert (data / "corpus/stroke_moves/03.jsonl").read_text(encoding="utf-8") == '{"page":1}\n'
    assert not (data / "feedback").exists()          # 别的前缀不动（照旧丢掉、只留备份）


def test_restore_prefers_db_and_existing(tmp_path):
    bk, data = _bk(tmp_path), tmp_path / "data"
    data.mkdir()
    assert W._restore_local_only(bk, data, base={"corpus/stroke_moves/03.jsonl": "sha"}) == []
    (data / "corpus/stroke_moves").mkdir(parents=True)
    (data / "corpus/stroke_moves/03.jsonl").write_text("new\n", encoding="utf-8")
    assert W._restore_local_only(bk, data, base={}) == []
    assert (data / "corpus/stroke_moves/03.jsonl").read_text(encoding="utf-8") == "new\n"


def test_restore_without_backup_is_noop(tmp_path):
    assert W._restore_local_only(None, tmp_path, {}) == []
    assert W._restore_local_only(tmp_path / "none", tmp_path, {}) == []
