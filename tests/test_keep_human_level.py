import json

import pytest

from guji_manager.ops import keep_human as KH


def _w(tmp_path, row):
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def test_ai_level_row_rejected_not_ignored(tmp_path):
    with pytest.raises(ValueError, match="ai-audit"):
        KH.load_specs(_w(tmp_path, {"v": "relabel", "instance_id": "v2:01:1:1:1", "char": "別", "level": "ai"}))
    with pytest.raises(ValueError, match="ai-audit"):
        KH.load_specs(_w(tmp_path, {"kind": "glyph_audit", "payload": {"v": "relabel", "instance_id": "v2:01:1:1:1", "char": "別", "level": "ai"}}))


def test_human_or_missing_level_ok(tmp_path):
    for extra in ({}, {"level": "human"}):
        specs, _ = KH.load_specs(_w(tmp_path, {"v": "relabel", "instance_id": "v2:01:1:1:1", "char": "別", **extra}))
        assert specs[0]["v"] == "relabel"
