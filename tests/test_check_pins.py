import json
from types import SimpleNamespace as R

import pytest

from guji_manager import check_pins as C
from guji_manager.datastore import derived_pins_gate as G

REL = "ws/feedback/verdicts/char-segmentation/column-slots/items.jsonl"


def pin(id="003:89:10", n=2, **k):
    return {"id": id, "status": "active", "label_origin": "derived", "expected": {"n_slots": n}, "input": {}, **k}


def row(d, rel=REL):
    return R(src_path=rel, src_line=1, raw=json.dumps(d, ensure_ascii=False))


CH = ["char", 0, 1]


def test_slots_count_pairs_per_run():
    assert C.slots_of([CH, ["a", 0, 1], ["b", 0, 1], ["a", 1, 2], CH, ["b", 3, 4]]) == 5


def test_unchecked_derived_pin_refused_others_pass():
    rows = [row(pin()), row(pin(id="1:1:2", status="retired")), row(pin(id="1:1:3", label_origin="human")),
            row(pin(id="1:1:4"), rel=REL.replace("column-slots", "manual-cells"))]
    bad = G.check_push("ws", rows)
    assert [b["id"] for b in bad] == ["003:89:10"]
    assert "check-pins" in G.message(bad)


def test_compare_only_stamps_agreeing_or_seen():
    pins = [pin("1:1:1"), pin("1:1:2"), pin("1:1:3"), pin("1:1:4"), pin("2:1:1")]
    res = C.compare(pins, {"1:1:1": [CH, CH], "1:1:2": [CH], "1:1:4": [CH]}, {"1:1:4"}, {"1"})
    assert [r["verdict"] for r in res] == [C.AGREE, C.DIFF, C.NO_CUTS, C.SEEN]
    done = C.stamp(pins[0], res[0], "g4", "t")
    assert done["input"]["check"] == {"by": "model:g4", "n_slots": 2, "n_model": 2, "ts": "t"}
    assert done["expected"] == pins[0]["expected"]
    assert G.check_push("ws", [row(done)]) == []


def test_check_void_after_slots_changed():
    p = pin()
    done = C.stamp(p, C.compare([p], {}, {p["id"]}, set())[0], "", "t")
    assert not G.needs_check(done)
    assert G.needs_check({**done, "expected": {"n_slots": 3}})


def test_cli_lists_and_writes(tmp_path, monkeypatch, capsys):
    from guji_manager import _cv, cli_seg
    f = tmp_path / "char-segmentation/column-slots/items.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("".join(json.dumps(p) + "\n" for p in (pin("1:1:1"), pin("1:1:2"))))
    monkeypatch.setattr(_cv, "verdicts_root", lambda: tmp_path)
    cuts = tmp_path / "m.jsonl"
    cuts.write_text(json.dumps({"id": "1:1:1", "cells": [CH, CH]}) + "\n" + json.dumps({"id": "1:1:2", "cells": [CH]}) + "\n")
    a = R(workspace=None, cuts=str(cuts), model="g4", seen=[], books=[], write=True)
    with pytest.raises(SystemExit) as e:
        cli_seg._cmd_check_pins(a)
    assert e.value.code == 3 and "1:1:2\t钉 2\t模型 1" in capsys.readouterr().out
    got = {r["id"]: r for r in map(json.loads, f.read_text().splitlines())}
    assert got["1:1:1"]["input"]["check"]["by"] == "model:g4" and got["1:1:2"]["input"] == {}
    assert all(r["expected"]["n_slots"] == 2 for r in got.values())
