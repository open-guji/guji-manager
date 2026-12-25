"""册名写法不止一种：补记行（level=human）落在 003.jsonl／001.jsonl，本册叫 03／01，人裁读取要认（12-23 查漏）。"""
import json

from guji_manager import human_follow as HF
from guji_manager import land_web as LW


def _w(d, name, rows):
    (d / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _setup(tmp_path):
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    _w(d, "03", [{"id": "a", "kind": "confirm", "level": "human", "value": "甲", "cell_key": "03:1:1:1", "u": 5, "ts": "2026-12-01T00:00:00Z"}])
    _w(d, "003", [
        {"id": "bf:b", "kind": "confirm", "level": "human", "value": "乙", "cell_key": "003:2:1:1", "u": 6, "ts": "2026-12-22T00:00:00Z"},
        {"id": "c", "kind": "confirm", "level": "reader", "confirmed": 1, "value": "丙", "cell_key": "003:3:1:1", "u": 7, "ts": "2026-12-02T00:00:00Z"},
        {"id": "d", "kind": "confirm", "level": "reader", "value": "丁", "cell_key": "003:4:1:1", "u": 8, "ts": "2026-12-02T00:00:00Z"}])
    _w(d, "3", [{"id": "e", "kind": "confirm", "level": "human", "value": "戊", "cell_key": "3:5:1:1", "u": 9, "ts": "2026-12-03T00:00:00Z"}])
    return tmp_path


def test_spelling_files_order_and_flag(tmp_path):
    root = _setup(tmp_path)
    got = [(p.stem, b) for p, b in HF.spelling_files(root, "03")]
    assert got[0] == ("03", False) and sorted(got[1:]) == [("003", True), ("3", True)]
    assert HF.spelling_files(root, "04") == []


def test_iter_valid_human_reads_backfill_in_other_spelling(tmp_path):
    root = _setup(tmp_path)
    ids = {r["id"] for r in HF.iter_valid_human(root, "03")}
    assert ids == {"a", "bf:b", "c", "e"}                  # 未确认的读者票 d 仍不算


def test_center_human_cells_unifies_volume_segment(tmp_path):
    root = _setup(tmp_path)
    assert LW.center_human_cells(root, "03") == {"03:1:1:1", "03:2:1:1", "03:3:1:1", "03:5:1:1"}
