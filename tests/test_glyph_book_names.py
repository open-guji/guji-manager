"""字形库实例号旧册名报警（CV4 12-22）：脉经现状（第 1 册写了 aliases，2–6 没写）要报出来，补完 aliases 归 0。"""
from __future__ import annotations

import sqlite3

from guji_manager.ops import glyph_book_names as B


def _mk(tmp_path, ids, name="g.db"):
    p = tmp_path / name
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE instances(instance_id TEXT PRIMARY KEY)")
    c.executemany("INSERT INTO instances VALUES(?)", [(i,) for i in ids])
    c.commit()
    c.close()
    return p


def test_segment():
    assert B.book_segment("v2:01:28:10:10") == "01"
    assert B.book_segment("v2:vol01:12:2:19a") == "vol01"
    assert B.book_segment("01:28:10:10") is None


def test_mjing_like_state_reports_then_clears(tmp_path):
    # 现名 1、2、3、4…；库里是旧名 01（有 aliases）、0X 型旧名对不上数值（如 m02：非纯数字）
    ids = ["v2:01:1:1:1", "v2:m02:1:1:1", "v2:m02:2:1:1", "v2:m03:1:1:1", "v2:1:1:1:1", "v2:2:1:1:1"]
    p = _mk(tmp_path, ids)
    table = [("1", ["01"]), ("2", []), ("3", [])]
    bad = B.stale_segments(B.count_segments(p), table)
    assert [(b["seg"], b["n"]) for b in bad] == [("m02", 2), ("m03", 1)]
    assert "m02×2" in B.warnings_for(p, table, book="脉经")[0]
    fixed = [("1", ["01"]), ("2", ["m02"]), ("3", ["m03"])]          # MJ 补完 aliases → 归 0
    assert B.stale_segments(B.count_segments(p), fixed) == []
    assert B.warnings_for(p, fixed) == []


def test_numeric_match_still_reported_without_alias(tmp_path):
    p = _mk(tmp_path, ["v2:02:1:1:1", "v2:1:1:1:1"])
    assert [b["seg"] for b in B.stale_segments(B.count_segments(p), [("1", []), ("2", [])])] == ["02"]   # 02≠2：没 aliases 就排不掉自身
    assert B.stale_segments(B.count_segments(p), [("1", []), ("2", ["02"])]) == []


def test_no_table_or_clean(tmp_path):
    p = _mk(tmp_path, ["v2:07:1:1:1"])
    assert B.warnings_for(p, []) == []
    assert B.warnings_for(_mk(tmp_path, ["v2:1:1:1:1"], "h.db"), [("1", [])]) == []
