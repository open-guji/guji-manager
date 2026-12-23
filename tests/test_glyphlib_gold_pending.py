import json

from guji_manager.ops import glyphlib


def _w(p, rows):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_select_skips_gold_pending(tmp_path):
    store = tmp_path / "s"
    (store / "instances").mkdir(parents=True)
    ev = tmp_path / "ev"
    ev.mkdir()
    _w(store / "instances" / "a.jsonl", [{"instance_id": "v2:1:1:1:1", "label_status": "human"},
                                         {"instance_id": "v2:1:1:1:2", "label_status": "human"}])
    _w(store / "exemplars.jsonl", [{"instance_id": "v2:1:1:1:1", "char": "宋"}, {"instance_id": "v2:1:1:1:2", "char": "宋"}])
    _w(store / "admissions.jsonl", [{"instance_id": "v2:1:1:1:1", "evidence": json.dumps({"gold_pending": True})},
                                    {"instance_id": "v2:1:1:1:2", "evidence": "{}"}])
    assert glyphlib.gold_pending_ids(store) == {"v2:1:1:1:1"}
    picked, stats = glyphlib.select(store, ev, min_batches=0)
    assert [r["instance_id"] for r in picked] == ["v2:1:1:1:2"]
    assert stats["gold_pending"] == 1
