"""导出字形库账本保住悬空范本行（GM2 12-04，全唐文 5,693 条）。"""
import json
import sqlite3

from guji_manager import _cv
from guji_manager.ops import glyph_export as GE


def _row(ch, iid, role="seed"):
    return {"added_at": "2026-10-29T19:06:02+00:00", "char": ch, "edition_tag": "ws", "instance_id": iid, "role": role}


def _dump(rows):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


class _DB:
    def __init__(self, ids, evictions=()):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE instances (instance_id TEXT)")
        self.conn.executemany("INSERT INTO instances VALUES (?)", [(i,) for i in ids])
        self.conn.execute("CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT)")
        self.conn.executemany("INSERT INTO evictions VALUES (?,?,?,?)", list(evictions))


def test_kept_rows_merge_in_cv_order(tmp_path, monkeypatch):
    live = [_row("一", "v2:004:1:1:1"), _row("人", "v2:001:2:1:1")]
    dangling = [_row("一", "v2:004:122:9:18"), _row("丁", "v2:005:3:1:1")]
    gone = _row("人", "v2:001:9:9:9")               # 实例在库、导出里却没有＝本机删掉的范本，不并回
    (tmp_path / "exemplars.jsonl").write_text(_dump(sorted(live + dangling + [gone], key=GE._key)), encoding="utf-8")

    def fake_export(db, out):                        # cv 导出：只写库里装着的范本（悬空的没装）
        (tmp_path / "exemplars.jsonl").write_text(_dump(sorted(live, key=GE._key)), encoding="utf-8")
        return {"exemplars": len(live)}
    monkeypatch.setattr(GE, "_cv_export_store", lambda: fake_export)
    rep = GE.export_store(_DB([r["instance_id"] for r in live] + [gone["instance_id"]]), tmp_path)
    assert rep["kept_dangling"] == 2 and rep["exemplars"] == 4
    got = (tmp_path / "exemplars.jsonl").read_text(encoding="utf-8")
    assert got == _dump(sorted(live + dangling, key=GE._key))


def test_no_old_file_is_plain_export(tmp_path, monkeypatch):
    monkeypatch.setattr(GE, "_cv_export_store",
                        lambda: (lambda db, out: (tmp_path / "exemplars.jsonl").write_text("", encoding="utf-8")
                                 or {"exemplars": 0}))
    assert GE.export_store(_DB([]), tmp_path) == {"exemplars": 0}


def test_cv_gateway_routes_here():
    assert _cv.export_store is GE.export_store


def test_locally_evicted_not_merged_back(tmp_path, monkeypatch):
    live = [_row("一", "v2:004:1:1:1")]
    old_ev = _row("丁", "v2:005:3:1:1")              # 撤例早于范本加入 → 仍算悬空，并回
    fresh = _row("人", "vol01:9:9:9")                # 本机刚撤／改键挪走 → 不并回
    (tmp_path / "exemplars.jsonl").write_text(_dump(sorted(live + [old_ev, fresh], key=GE._key)), encoding="utf-8")

    def fake_export(db, out):
        (tmp_path / "exemplars.jsonl").write_text(_dump(live), encoding="utf-8")
        return {"exemplars": 1}
    monkeypatch.setattr(GE, "_cv_export_store", lambda: fake_export)
    db = _DB([r["instance_id"] for r in live],
             [("v2:005:3:1:1", "丁", "old", "2026-10-01T00:00:00Z"),
              ("vol01:9:9:9", "人", "rekey:x:->v2:vol01:9:9:9", "2026-12-04T20:00:00Z")])
    rep = GE.export_store(db, tmp_path)
    assert rep["kept_dangling"] == 1
    assert "vol01:9:9:9" not in (tmp_path / "exemplars.jsonl").read_text(encoding="utf-8")
