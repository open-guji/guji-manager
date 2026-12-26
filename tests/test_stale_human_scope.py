from guji_manager.ops import stale_human as SH


def test_live_scope_pages():
    pc = {"snapshot": {"decide_ts": {"12": "2026-12-01T00:00:00Z", "126": "2026-12-01T00:00:00Z"}, "human_cells": {}}}
    rows = [{"cell_key": "29:12:1:1", "value": "甲", "level": "human", "unit": "cell", "kind": "confirm", "ts": "2026-12-20T00:00:00Z", "actor": "user", "id": 1}]
    full = SH.live(pc, rows)
    assert full["status"] == "stale" and full["pages"] == [12]
    assert SH.live(pc, rows, pages={126})["status"] == "ok"
