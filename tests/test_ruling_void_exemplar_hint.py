"""ruling_void 的「来源库人裁刻例」提示：evidence.level=ai 的不报，没记 level 的照报（GM3 12-28）。"""
import json
import sqlite3

from guji_manager.datastore.ruling_void import _human_exemplars_on


class _Cur:
    def __init__(self, db):
        self.db = db
        self._r = []

    def execute(self, sql, params=()):
        self._r = self.db.execute(sql.replace("%s", "?"), list(params)).fetchall()

    def fetchall(self):
        return self._r


def _db(rows):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE glyph_admissions (ws TEXT, instance_id TEXT, provenance TEXT, evidence TEXT)")
    for iid, prov, ev in rows:
        db.execute("INSERT INTO glyph_admissions VALUES ('w', ?, ?, ?)", (iid, prov, json.dumps(ev)))
    return db


def test_ai_level_not_counted_unknown_level_counted():
    db = _db([
        ("v2:a", "human", {"event": "evt_1", "level": "ai"}),
        ("v2:b", "human", {"event": "evt_2"}),
        ("v2:c", "human", {"event": "evt_3", "level": "human"}),
    ])
    out = _human_exemplars_on(_Cur(db), "w", ["evt_1", "evt_2", "evt_3"], "x", "y")
    assert out["n"] == 2 and set(out["例"]) == {"v2:b", "v2:c"}


def test_all_ai_level_gives_zero():
    db = _db([("v2:a", "human", {"event": "evt_1", "level": "ai"})])
    assert _human_exemplars_on(_Cur(db), "w", ["evt_1"], "x", "y")["n"] == 0
