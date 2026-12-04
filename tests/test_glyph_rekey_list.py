"""按批准清单改刻例键（GM2 12-04，殿本 rekey 14,254 条）。"""
import json
import sqlite3

from guji_manager.ops import glyph_rekey_list as GK

COLS = ["instance_id", "char", "key", "reason", "cell_then", "u", "target_u", "target_cell", "target_char",
        "target_iou", "size_diff", "rekey"]


def _db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
    CREATE TABLE instances (instance_id TEXT PRIMARY KEY, label TEXT, page TEXT, col INT, idx INT, bbox TEXT, updated_at TEXT);
    CREATE TABLE derived (instance_id TEXT); CREATE TABLE cluster_members (instance_id TEXT);
    CREATE TABLE approx_labels (instance_id TEXT);
    CREATE TABLE exemplars (glyph_id INT, instance_id TEXT, role TEXT, added_at TEXT);
    CREATE TABLE admissions (instance_id TEXT, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT);
    CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT);
    CREATE TABLE pairs (inst_a TEXT, inst_b TEXT);
    """)
    for iid, ch in [("vol01:10:1:10", "誚"), ("qiefen-boundfix-evicted:v2:vol01:87:7:8b", "刑"),
                    ("vol01:11:4:12", "之"), ("v2:vol01:11:4:12", "之"), ("vol01:12:1:1", "人")]:
        c.execute("INSERT INTO instances VALUES (?,?,?,?,?,?,?)", (iid, ch, "1", 1, 1, "[1,2,3,4]", ""))
        c.execute("INSERT INTO exemplars VALUES (1,?,?,?)", (iid, "seed", "2026-10-01"))
        c.execute("INSERT INTO admissions VALUES (?,?,?,?,?)", (iid, ch, "human", "{}", "2026-10-01"))
    return c


def _row(iid, ch, tgt, size="0.01", rk="rekey"):
    d = dict.fromkeys(COLS, "")
    d.update(instance_id=iid, char=ch, target_cell=tgt, size_diff=size, rekey=rk)
    return d


def test_plan_apply_only_listed():
    c = _db()
    rows = [_row("vol01:10:1:10", "誚", "01:10:1:10"),
            _row("qiefen-boundfix-evicted:v2:vol01:87:7:8b", "刑", "01:87:7:8b"),
            _row("vol01:11:4:12", "之", "01:11:4:12"),                  # 新键已有 → clash
            _row("vol01:12:1:1", "人", "01:12:1:1", size="")]            # 无尺寸 → 不在批准里
    p = GK.plan(c, rows)
    assert [t["new"] for t in p["todo"]] == ["v2:vol01:10:1:10", "v2:vol01:87:7:8b"]
    assert [x["instance_id"] for x in p["clash"]] == ["vol01:11:4:12"] and p["out_of_list"] == ["vol01:12:1:1"]
    assert not p["refused"]
    assert GK.apply(c, p["todo"][:1], now="2026-12-04T20:00:00Z") == 1
    assert c.execute("SELECT page, col, idx, bbox FROM instances WHERE instance_id='v2:vol01:10:1:10'").fetchone() == ("10", 1, 10, "[1,2,3,4]")
    assert c.execute("SELECT 1 FROM exemplars WHERE instance_id='vol01:10:1:10'").fetchone() is None
    ev = json.loads(c.execute("SELECT evidence FROM admissions WHERE instance_id='v2:vol01:10:1:10'").fetchone()[0])
    assert ev["rekeyed_from"] == "vol01:10:1:10"
    assert c.execute("SELECT reason FROM evictions WHERE instance_id='vol01:10:1:10'").fetchone()[0].endswith("->v2:vol01:10:1:10")
    assert c.execute("SELECT 1 FROM instances WHERE instance_id='vol01:12:1:1'").fetchone()   # 清单外不动
    p2 = GK.plan(c, rows)                                               # 重跑：改过的算 done，分批接着改
    assert p2["done"] == ["vol01:10:1:10"] and [t["old"] for t in p2["todo"]] == ["qiefen-boundfix-evicted:v2:vol01:87:7:8b"]


def test_refuse_char_or_cell_mismatch():
    c = _db()
    p = GK.plan(c, [_row("vol01:10:1:10", "誚", "01:10:1:11"), _row("vol01:12:1:1", "大", "01:12:1:1")])
    assert len(p["refused"]) == 2 and not p["todo"]
