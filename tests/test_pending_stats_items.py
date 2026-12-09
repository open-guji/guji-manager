"""pending-stats 读待审条目表（11-28 整张单撤后）：open 条目＝待审，已有落定事件的格扣掉；`--from-dir` 读网站 /api/pending 存下的单。"""
import json
import sqlite3
from pathlib import Path

import pytest

from guji_manager import pending_stats


def _db():
    con = sqlite3.connect(":memory:")
    con.executescript((Path(pending_stats.__file__).parent / "datastore" / "schema_d1.sql").read_text(encoding="utf-8"))
    con.execute("PRAGMA foreign_keys = OFF")
    # schema_d1.sql 已与线上一致：events 的 payload／target／u／level 都是由 raw 现算的虚拟列（CV0 11-28）
    return con


def _item(con, iid, vol, cell, u, state="open", line=1, doc=None):
    raw = {"u": u, "doc": doc or {"pending_reason": "hard_pair", "ref": {"c": "曰"}}}
    con.execute("INSERT INTO pending_items (ws, src_path, src_line, item_id, ver, book, vol, cell, state, at, raw, rev) "
                "VALUES ('w', 'p/001.items.jsonl', ?, ?, 1, 'bk', ?, ?, ?, '2026-11-01', ?, 1)",
                (line, iid, vol, cell, state, json.dumps(raw, ensure_ascii=False)))


def _event(con, eid, u, key, level="human"):
    raw = {"payload": {"v": "confirm", "level": level}, "target": {"unit": "cell", "key": key, "anchor": {"u": u}}}
    con.execute("INSERT INTO events (ws, src_path, id, stream, book, kind, actor, ts, src_line, raw, rev) "
                "VALUES ('w', 'e.jsonl', ?, 'events', 'bk', 'confirm', 'user', '2026-11-27T00:00:00Z', 1, ?, 1)",
                (eid, json.dumps(raw, ensure_ascii=False)))


def test_load_items_subtracts_settled(monkeypatch):
    con = _db()
    _item(con, "pi_a", "vol01", "1:1:1", 11, line=1)
    _item(con, "pi_b", "vol01", "1:1:2", 12, line=2)
    _item(con, "pi_c", "vol02", "3:1:1", 21, line=3)
    _item(con, "pi_d", "vol01", "1:1:3", 13, state="resolved", line=4)
    _event(con, "ev1", 12, "vol01:1:1:2")
    monkeypatch.setattr("guji_manager.dbconfig.apply_env", lambda: None)
    monkeypatch.setattr("guji_manager.datastore.connect.connect", lambda *a, **k: con)
    allopen = pending_stats.load_items("w", "bk", None, settled=False)
    assert sum(len(d["cells"]) for d in allopen.values()) == 3
    assert list(pending_stats.load_items("w", "bk", {2}, settled=False)) == ["002"]
    pytest.importorskip("open_guji_cv")      # 扣落定走 settle_sync，包 manager.feedback，要装 cv
    lists = pending_stats.load_items("w", "bk", None)
    assert {v: [c["u"] for c in d["cells"]] for v, d in lists.items()} == {"001": [11], "002": [21]}
    assert lists["001"]["cells"][0]["pending_reason"] == "hard_pair"


def test_from_dir_web_sheet(tmp_path, monkeypatch):
    monkeypatch.setattr(pending_stats, "_group_of", lambda ch: None)
    sheet = {"found": True, "cells": [{"cell": "7:1:13", "c": "子", "review": "pending", "id": "pi_x", "ver": 2, "u": 946,
                                       "pending_reason": "hard_pair", "pending_reason_cause": "Z"}], "live": {"hidden": 3, "of": 4}}
    (tmp_path / "044.pending.json").write_text(json.dumps(sheet, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    assert pending_stats.main(["--from-dir", str(tmp_path), "--out", str(out)]) == 0
    assert json.loads((out / "summary.json").read_text(encoding="utf-8"))["n"] == 1


def test_load_dir_one_digit_vol(tmp_path):
    """朱楓林集册号 1 位：1.pending.json 不能按前 3 个字符取册号（11-30 报 ValueError）。"""
    import json as _j
    from guji_manager.pending_stats import _vol_of_name, load_dir
    (tmp_path / "1.pending.json").write_text(_j.dumps({"cells": []}), encoding="utf-8")
    (tmp_path / "053.pending.json").write_text(_j.dumps({"cells": []}), encoding="utf-8")
    lists, _, _ = load_dir(tmp_path, {1})
    assert list(lists) == ["001"]
    assert _vol_of_name("vol01.pending.json") == "001" and _vol_of_name("x.pending.json") is None


def test_main_dict_grp_and_ref(tmp_path):
    """网站 /api/pending 的 grp 是 {"id","m"}、ref 可能套两层字典（11-30 朱楓林集 0.7.37 TypeError unhashable dict）。"""
    d = tmp_path / "in"
    d.mkdir()
    cells = [
        {"cell": "107:5:5", "pending_reason": "group_weak", "pending_reason_cause": "C",
         "grp": {"id": "ry", "m": ["戊", "戌"]}, "ref": {"c": "戊"}},
        {"cell": "107:5:6", "pending_reason": "occluded_with_ref", "pending_reason_cause": "D",
         "ref": {"c": {"c": "曰"}}, "occ": {}},
        {"cell": "107:5:7", "pending_reason": "hard_pair", "pending_reason_cause": "I",
         "refc": {"c": "之"}, "lib_top": [{"c": {"c": "乏"}}]},
    ]
    (d / "1.pending.json").write_text(json.dumps({"cells": cells}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    assert pending_stats.main(["--from-dir", str(d), "--out", str(out)]) == 0
    tsv = (out / "cells.tsv").read_text(encoding="utf-8").splitlines()
    rows = {ln.split("\t")[1]: dict(zip(tsv[0].split("\t"), ln.split("\t"))) for ln in tsv[1:]}
    assert rows["107:5:5"]["key"] == "ry"
    assert rows["107:5:6"]["ref"] == "曰"
    assert rows["107:5:7"]["ref"] == "之" and rows["107:5:7"]["top"] == "乏"


def test_db_mode_requires_ws_and_text(tmp_path, capsys):
    """连库统计漏给 --ws/--text 不再默认殿本（以前漏给会把殿本数当成本书的，GM2 12-06）。"""
    import pytest
    with pytest.raises(SystemExit) as e:
        pending_stats.main(["--out", str(tmp_path / "o")])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "--ws" in err and "siku-zongmu" in err and "96mid1ogzk" in err
