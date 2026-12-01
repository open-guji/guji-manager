"""`datastore.dangling_exemplars`：只删实例与入库都找不到的范本行（12-01 殿本 75 条）。"""
from __future__ import annotations

import json

import pytest

from guji_manager.datastore import dangling_exemplars as D


def _jl(rows):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")


def _files():
    ex = [{"edition_tag": "96mid1ogzk", "char": c, "instance_id": i, "role": "seed", "added_at": "t"}
          for c, i in (("大", "v2:vol01:1:1:1"), ("○", "v2:vol04:79:7:11"), ("學", "v2:vol01:105:2:19"),
                       ("士", "v2:vol02:3:1:1"), ("人", "v2:vol05:2:2:2"))]
    return {D.EXEMPLARS: _jl(ex),
            "output/glyph_store/instances/vol01.jsonl": _jl([{"instance_id": "v2:vol01:1:1:1"}]),
            "output/glyph_store/instances/v2.jsonl": _jl([{"instance_id": "v2:02:3:1:1"}]),
            D.ADMISSIONS: _jl([{"instance_id": "v2:vol05:2:2:2"}]),
            "workspace.yaml": b"id: x\n"}


def test_vol_variants():
    assert D.vol_variants("v2:vol01:88:1:14a") == ["v2:01:88:1:14a", "v2:001:88:1:14a", "v2:1:88:1:14a", "v2:vol1:88:1:14a"]
    assert "v2:vol04:79:7:11" in D.vol_variants("v2:04:79:7:11")
    assert D.vol_variants("v2:bxgb:1:1:1") == []


def test_plan_drops_only_dangling_and_keeps_renamed():
    p = D.plan(_files())
    assert sorted(d["instance_id"] for d in p["drop"]) == ["v2:vol01:105:2:19", "v2:vol04:79:7:11"]
    assert [d["instance_id"] for d in p["renamed"]] == ["v2:vol02:3:1:1"]      # 实例在 v2:02:…，册号换名，不删
    left = [json.loads(x)["instance_id"] for x in p["new_exemplars"].decode().splitlines()]
    assert left == ["v2:vol01:1:1:1", "v2:vol02:3:1:1", "v2:vol05:2:2:2"]     # 入库在就不算悬空；其余行原样、顺序不变


def test_plan_with_list_reports_mismatches():
    want = [{"instance_id": "v2:vol04:79:7:11", "glyph_char": "○"}, {"instance_id": "v2:vol01:1:1:1"},
            {"instance_id": "v2:vol09:9:9:9"}, {"instance_id": "v2:vol02:3:1:1"}]
    p = D.plan(_files(), want)
    assert [d["instance_id"] for d in p["drop"]] == ["v2:vol04:79:7:11"]       # 清单外的悬空行（105:2:19）不动
    assert [w["instance_id"] for w in p["not_dangling"]] == ["v2:vol01:1:1:1"]
    assert [w["instance_id"] for w in p["not_found"]] == ["v2:vol09:9:9:9"]
    assert [d["instance_id"] for d in p["renamed"]] == ["v2:vol02:3:1:1"]
    s = D.summary(p)
    assert s["drop"] == 1 and s["drop_by_role"] == {"seed": 1}


def test_plan_list_char_must_match():
    p = D.plan(_files(), [{"instance_id": "v2:vol04:79:7:11", "glyph_char": "〇"}])
    assert p["drop"] == []


def test_check_import():
    ok = {"per_table": {"glyph_exemplars": {"rows": 3, "insert": 0, "update": 0, "delete": 2, "moved": 1},
                        "source_files": {"update": 1}, "glyph_instances": {"rows": 0}}}
    D.check_import(ok, 2)
    with pytest.raises(SystemExit):
        D.check_import(ok, 3)
    bad = {"per_table": {**ok["per_table"], "glyph_instances": {"delete": 1}}}
    with pytest.raises(SystemExit):
        D.check_import(bad, 2)
