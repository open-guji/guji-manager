"""glyph-db stale：重切后刻例图过期清单（只读）。"""
import json
import sqlite3

from guji_manager.ops import glyph_stale as GS


def _line(page, ts, umap, boxes, lineage=(), view=False):
    d = {"kind": "uid_ledger", "v": 1, "id": f"x{ts}", "ts": ts, "book": "1", "page": page,
         "cells_sha": "s", "map": umap, "boxes": boxes, "lineage": list(lineage)}
    if view:
        d["view"] = True
    return d


def test_scan(tmp_path):
    root = tmp_path / "uid"
    root.mkdir()
    L = [_line(3, "2026-11-01", {"1:3:1:1": 1, "1:3:1:2": 2, "1:3:1:3": 3, "1:3:1:4": 4},
               {"1:3:1:1": [0, 0, 10, 10], "1:3:1:2": [0, 10, 10, 10], "1:3:1:3": [0, 20, 10, 10], "1:3:1:4": [0, 30, 10, 10]}),
         # 重切：1 不动、2 下移一半、3 并进 4、4 改号成 3
         _line(3, "2026-12-01", {"1:3:1:1": 1, "1:3:1:2": 2, "1:3:1:3": 4},
               {"1:3:1:1": [0, 0, 10, 10], "1:3:1:2": [0, 15, 10, 10], "1:3:1:3": [0, 30, 10, 10]},
               [{"u": 3, "into": 4}])]
    (root / "1.jsonl").write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in L), encoding="utf-8")
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE instances (instance_id TEXT, label TEXT)")
    c.execute("CREATE TABLE admissions (instance_id TEXT, char TEXT, admitted_at TEXT)")
    for iid, ch in (("v2:1:3:1:1", "甲"), ("v2:1:3:1:2", "乙"), ("v2:1:3:1:3", "丙"), ("v2:1:3:1:4", "丁"),
                    ("v2:2:1:1:1", "戊"), ("other", "己")):
        c.execute("INSERT INTO instances VALUES (?,?)", (iid, ch))
        c.execute("INSERT INTO admissions VALUES (?,?,?)", (iid, ch, "2026-11-15"))
    rows, stat = GS.scan(c, ledger_root=root, amap={})
    got = {r["instance_id"]: (r["reason"], r["cell_now"]) for r in rows}
    assert got == {"v2:1:3:1:2": ("box_moved", "1:3:1:2"), "v2:1:3:1:3": ("into", "1:3:1:3"),
                   "v2:2:1:1:1": ("no_ledger", ""), "other": ("old_key_unparsed", "")}
    assert stat["ok"] == 2 and stat["old_key_unparsed"] == 1          # 1 没动；4 改号成 3 但框没动
    rk = {r["instance_id"]: (r["rekey"], r["target_u"], r["target_cell"]) for r in rows}
    assert rk["v2:1:3:1:2"] == ("none", "", "")              # 建账框 [0,10] 现在没有格 ≥0.9
    assert rk["v2:1:3:1:3"] == ("none", "", "")              # 并进 4 的那格：建账框 [0,20] 现在没格
    assert rk["v2:2:1:1:1"][0] == "no_box"
    rows, _ = GS.scan(c, {"2"}, ledger_root=root, amap={})
    assert [r["instance_id"] for r in rows] == ["v2:2:1:1:1"]
    GS.write_tsv(rows, tmp_path / "o.tsv")
    assert (tmp_path / "o.tsv").read_text(encoding="utf-8").startswith("instance_id\tchar")


def test_iou():
    assert GS.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert GS.iou([0, 0, 10, 10], [20, 20, 5, 5]) == 0.0


def test_old_keys_and_rekey(tmp_path):
    root = tmp_path / "uid"
    root.mkdir()
    L = [_line(3, "2026-11-01", {"1:3:1:1": 1, "1:3:1:2": 2}, {"1:3:1:1": [0, 0, 10, 10], "1:3:1:2": [0, 10, 10, 10]}),
         # 重切：格号对调（框跟着走）
         _line(3, "2026-12-01", {"1:3:1:1": 2, "1:3:1:2": 1}, {"1:3:1:1": [0, 10, 10, 10], "1:3:1:2": [0, 0, 10, 10]})]
    (root / "1.jsonl").write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in L), encoding="utf-8")
    assert GS.old_key_v2("qiefen-boundfix-evicted:v2:vol01:87:7:8b") == "v2:vol01:87:7:8b"
    assert GS.old_key_v2("bare~r3~vol01~46~8~-2") == "v2:vol01:46:8:-2"
    assert GS.old_key_v2("vol01:010:7:10") == "v2:vol01:10:7:10"
    assert GS.old_key_v2("v1~r2~vol01~10~7~10a") == "v2:vol01:10:7:10a"
    assert GS.old_key_v2("weird") is None
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE instances (instance_id TEXT, label TEXT)")
    c.execute("CREATE TABLE admissions (instance_id TEXT, char TEXT, admitted_at TEXT)")
    for iid in ("v1~r2~1~3~1~1", "qiefen-shift-evicted:v2:1:3:1:2"):
        c.execute("INSERT INTO instances VALUES (?,?)", (iid, "甲"))
        c.execute("INSERT INTO admissions VALUES (?,?,?)", (iid, "甲", "2026-11-15"))
    rows, stat = GS.scan(c, ledger_root=root, amap={})
    got = {r["instance_id"]: (r["reason"], r["key"], r["rekey"], r["target_u"], r["target_cell"]) for r in rows}
    assert got == {"v1~r2~1~3~1~1": ("old_key", "old", "rekey", 1, "1:3:1:2"),
                   "qiefen-shift-evicted:v2:1:3:1:2": ("old_key", "old", "rekey", 2, "1:3:1:1")}
    assert stat["old_key"] == 2
    GS.write_tsv(rows, tmp_path / "r.tsv", GS.REKEY_COLS)
    assert (tmp_path / "r.tsv").read_text(encoding="utf-8").splitlines()[0].endswith("target_iou\tsize_diff\trekey")
    rows[0]["char"] = "甲"
    rows[1]["char"] = "甲"
    st = GS.check_text(rows, lambda b: {1: "甲", 2: ""})
    assert st == {"rekey": 1, "target_blank": 1}
    assert GS.check_text([dict(rows[0], rekey="rekey")], lambda b: {1: "乙"}) == {"char_diff": 1}
    assert GS.check_text([dict(rows[0], rekey="rekey")], lambda b: None) == {"no_text": 1}
