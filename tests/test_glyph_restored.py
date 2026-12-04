"""mark-restored：撤后补回的刻例在撤例 reason 补 restored（CV0 12-04）。"""
import sqlite3

from guji_manager.ops import glyph_restored as GR
from guji_manager.ops.glyph_evicted import evicted_now_db


def _db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT)")
    c.execute("CREATE TABLE admissions (instance_id TEXT, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT)")
    c.execute("CREATE TABLE instances (instance_id TEXT)")
    c.executemany("INSERT INTO evictions VALUES (?,?,?,?)", [
        ("a", "陽", "keep-human", "2026-12-04T07:28:59Z"),     # 撤后补回
        ("b", "降", "keep-human", "2026-12-04T07:28:59Z"),     # 撤了没回
        ("c", "絕", "x | restored 2026-12-04T09:00:00Z: y", "2026-12-04T07:28:59Z"),
        ("d", "甘", "old", "2026-12-04T07:28:59Z")])           # 准入早于撤例
    for i, t in (("a", "2026-12-04T08:33:34Z"), ("c", "2026-12-04T08:33:34Z"), ("d", "2026-11-23T03:12:54Z")):
        c.execute("INSERT INTO admissions VALUES (?,?,?,?,?)", (i, "", "human", "{}", t))
        c.execute("INSERT INTO instances VALUES (?)", (i,))
    return c


def test_plan_and_apply(tmp_path):
    c = _db()
    rows = {r["instance_id"]: r for r in GR.plan(c, ["a", "b", "c", "d", "z"])}
    assert rows["a"]["ok"] and rows["c"].get("skip")
    assert not rows["b"]["ok"] and not rows["d"]["ok"] and not rows["z"]["ok"]
    assert GR.apply(c, [rows["a"]], "QTW 字形线原样补回", now="T") == 1
    r = c.execute("SELECT reason FROM evictions WHERE instance_id='a'").fetchone()[0]
    assert r == "keep-human | restored T: QTW 字形线原样补回"
    assert GR.plan(c, ["a"])[0].get("skip")                    # 幂等
    assert "a" not in evicted_now_db(c) and "b" in evicted_now_db(c)


def test_load_ids(tmp_path):
    p = tmp_path / "x.tsv"
    p.write_text("instance_id\t标\nv2:002:173:8:4\t陽\nv2:005:19:9:13\t降\n", encoding="utf-8")
    assert GR.load_ids(p) == ["v2:002:173:8:4", "v2:005:19:9:13"]
    q = tmp_path / "y.txt"
    q.write_text("a\n# c\nb\n", encoding="utf-8")
    assert GR.load_ids(q) == ["a", "b"]
