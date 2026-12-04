import json

import pytest

from guji_manager import cli_refvotes as R

ITEMS = {"vol01_1": {"id": "vol01_1", "cell": "vol01 12:3:5"},
         "vol01_2": {"id": "vol01_2", "cell": "vol01 12:4:6b"},
         "vol01_3": {"id": "vol01_3", "cell": "vol01 13:1:1"}}


def vote(i, v, at, u=10):
    return {"id": i, "at": at, "u": u, "v": v, "book": "甲", "wiki": "乙"}


def test_events_levels_shapes_retract(tmp_path):
    (tmp_path / "vol01.yaml").write_text("source_rev: 4\n", encoding="utf-8")
    ev = R.build_events([vote("vol01_1", "wiki", "2026-12-03T10:00:00Z"), vote("vol01_2", "unclear", "2026-12-03T10:01:00Z", 11),
                         vote("vol01_3", "book", "2026-12-03T10:02:00Z", 12)], ITEMS, "H-x-ref2", "sheldon", str(tmp_path))
    assert [e["payload"].get("shape") for e in ev] == ["乙", None, "甲"]
    for e in ev:
        pl = e["payload"]
        assert pl["level"] == "human" and pl["by"] == "sheldon" and pl["channel"] == "console" and "source" not in pl
        assert e["target"]["anchor"]["source_rev"] == 4
    assert ev[1]["payload"]["v"] == "skip" and ev[1]["payload"]["retract"] is True
    assert ev[1]["target"]["slot"] == 6 and ev[1]["target"]["key"] == "vol01:12:4:6b"


def test_no_source_rev_when_yaml_has_none_and_latest_wins(tmp_path):
    (tmp_path / "vol01.yaml").write_text("name: x\n", encoding="utf-8")
    ev = R.build_events([vote("vol01_1", "wiki", "2026-12-03T10:00:00Z"), vote("vol01_1", "book", "2026-12-03T11:00:00Z")],
                        ITEMS, "B", "sheldon", str(tmp_path))
    assert len(ev) == 1 and ev[0]["payload"]["shape"] == "甲" and "source_rev" not in ev[0]["target"]["anchor"]


def test_missing_yaml_or_u_or_item_stops(tmp_path):
    with pytest.raises(SystemExit):
        R.build_events([vote("vol01_1", "wiki", "2026-12-03T10:00:00Z")], ITEMS, "B", "s", str(tmp_path))
    (tmp_path / "vol01.yaml").write_text("", encoding="utf-8")
    with pytest.raises(SystemExit):
        R.build_events([vote("vol01_1", "wiki", "2026-12-03T10:00:00Z", u=None)], ITEMS, "B", "s", str(tmp_path))
    with pytest.raises(SystemExit):
        R.build_events([vote("zzz_1", "wiki", "2026-12-03T10:00:00Z")], ITEMS, "B", "s", str(tmp_path))
    with pytest.raises(SystemExit):
        R.build_events([vote("vol01_1", "??", "2026-12-03T10:00:00Z")], ITEMS, "B", "s", str(tmp_path))


def test_cli_dry_run_writes_nothing(tmp_path, capsys):
    import argparse
    vd = tmp_path / "v"; vd.mkdir()
    (vd / "a.json").write_text(json.dumps(vote("vol01_1", "wiki", "2026-12-03T10:00:00Z")), encoding="utf-8")
    (tmp_path / "items.json").write_text(json.dumps(list(ITEMS.values())), encoding="utf-8")
    (tmp_path / "vol01.yaml").write_text("", encoding="utf-8")
    out = tmp_path / "o.jsonl"
    a = argparse.Namespace(votes_dir=str(vd), items=str(tmp_path / "items.json"), batch="B", by="sheldon",
                           books_dir=str(tmp_path), out=str(out), dry_run=True)
    R.cmd_refvotes(a)
    assert not out.exists() and "dry-run" in capsys.readouterr().out
    a.dry_run = False
    R.cmd_refvotes(a)
    assert len(out.read_text(encoding="utf-8").splitlines()) == 1
