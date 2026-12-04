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


class _GDB:
    def __init__(self, conn):
        self.conn = conn


def _evict(db, iid, reason=None):
    for t in ("instances", "exemplars", "admissions", "derived"):
        db.conn.execute(f"DELETE FROM {t} WHERE instance_id=?", (iid,))
    db.conn.execute("INSERT INTO evictions VALUES (?,?,?,?)", (iid, None, reason, "2026-12-04T21:00:00Z"))


def test_dedup_keeps_human_then_exemplar_then_live():
    c = _db()
    # A：旧机器、现行 auto；B：旧人裁、现行 auto；C：两边人裁范本；D：旧人裁范本、现行人裁非范本
    for old, new, ch, po, pn, nex in [("vol01:20:1:1", "v2:vol01:20:1:1", "甲", "align", "auto", True),
                                       ("vol01:20:1:2", "v2:vol01:20:1:2", "乙", "human", "auto", True),
                                       ("vol01:20:1:3", "v2:vol01:20:1:3", "丙", "human", "human", True),
                                       ("vol01:20:1:4", "v2:vol01:20:1:4", "丁", "human", "human", False)]:
        for iid, prov, ex in ((old, po, True), (new, pn, nex)):
            c.execute("INSERT INTO instances VALUES (?,?,?,?,?,?,?)", (iid, ch, "20", 1, 1, None, ""))
            c.execute("INSERT INTO admissions VALUES (?,?,?,?,?)", (iid, ch, prov, "{}", "2026-10-01"))
            if ex:
                c.execute("INSERT INTO exemplars VALUES (1,?,?,?)", (iid, "seed", "2026-10-01"))
    rows = [_row(f"vol01:20:1:{i}", ch, f"01:20:1:{i}") for i, ch in zip(range(1, 5), "甲乙丙丁")]
    p = GK.plan(c, rows)
    assert [(t["klass"], t["keep"]) for t in p["clash"]] == [("A", "live"), ("B", "old"), ("C", "live"), ("D", "old")]
    rep = GK.apply_dedup(_GDB(c), p["clash"], evict=_evict, now="2026-12-04T21:00:01Z")
    assert rep["evicted_old"] == 2 and rep["evicted_live_then_rekey"] == 2
    prov = dict(c.execute("SELECT instance_id, provenance FROM admissions WHERE instance_id LIKE 'v2:vol01:20:%'"))
    assert prov == {"v2:vol01:20:1:1": "auto", "v2:vol01:20:1:2": "human", "v2:vol01:20:1:3": "human",
                    "v2:vol01:20:1:4": "human"}
    assert c.execute("SELECT count(*) FROM instances WHERE instance_id LIKE 'vol01:20:%'").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM exemplars WHERE instance_id LIKE 'v2:vol01:20:%'").fetchone()[0] == 4
    p2 = GK.plan(c, rows)
    assert not p2["clash"] and not p2["refused"] and len(p2["done"]) == 4
