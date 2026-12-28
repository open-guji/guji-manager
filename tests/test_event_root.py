import json
import sqlite3

from guji_manager.event_root import in_roots, root_id, with_roots
from guji_manager.ops import glyph_release_gate as G
from guji_manager.ops.sample_retire import find_samples


def test_root_id_only_strips_migration_suffix():
    assert root_id("evt_A_000001~q~r~r~u") == "evt_A_000001"
    assert root_id("evt_A_000001~u") == "evt_A_000001"
    assert root_id("evt_A_000001~r") == "evt_A_000001"
    assert root_id("evt_A_000001~basis_12") == "evt_A_000001~basis_12"     # 不是迁移抄件
    assert root_id("evt_A_000001~7") == "evt_A_000001~7"
    assert root_id(None) == ""


def test_in_roots_both_directions():
    r = with_roots({"evt_A_1", "evt_B_2~q"})
    assert in_roots("evt_A_1~q~r", r)           # 抄件号命中原号
    assert in_roots("evt_B_2", r)               # 原号命中抄件号的根
    assert not in_roots("evt_C_3~u", r)
    assert not in_roots("", r)


def test_find_samples_recognizes_q_r_suffix():
    adm = [("v2:1:1:1:1", "字", "human", json.dumps({"event": "evt_A_1~q~r"}))]
    out = find_samples(adm, {"v2:1:1:1:1"}, set(), {"evt_A_1"})
    assert [x["iid"] for x in out["retire"]] == ["v2:1:1:1:1"]


def test_release_gate_voided_instances_recognizes_suffix(tmp_path):
    db = tmp_path / "g.db"
    c = sqlite3.connect(db)
    c.execute("create table admissions (instance_id text, provenance text, evidence text)")
    c.execute("insert into admissions values ('i1','human', ?)", (json.dumps({"event": "evt_A_1~q~r~u"}),))
    c.execute("insert into admissions values ('i2','human', ?)", (json.dumps({"event": "evt_Z_9"}),))
    c.commit(); c.close()
    assert G._voided_instances(db, frozenset({"evt_A_1"})) == {"i1"}
