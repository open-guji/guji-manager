import json
from types import SimpleNamespace as N
from guji_manager.ops import ledger_vs_pack as L


def test_uncovered(tmp_path):
    d = tmp_path / "14" / "cell_shrink"; d.mkdir(parents=True)
    (d / "p0001.json").write_text(json.dumps({"char_index": {"columns": [{"chars": [{"id": "14:1:1:1"}, {"id": "14:1:1:2"}]}]}}))
    led = N(current=lambda: {"14:1:1:1": 1, "14:1:1:2": 2, "14:1:1:3": 3, "14:1:1:4": 4})
    char = {"pages": [{"columns": [{"cells": [{"u": 3}]}]}]}
    r = L.uncovered(led, tmp_path, "14", char)
    assert r["book_uses"] == ["1:1:3"] and r["free"] == ["1:1:4"] and r["pages"] == {1: 2}
    assert "error" in L.uncovered(led, tmp_path / "x", "14")
