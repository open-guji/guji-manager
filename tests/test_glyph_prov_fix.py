import json
import sqlite3

from guji_manager.ops import glyph_prov_fix as F


def _db(tmp_path):
    c = sqlite3.connect(tmp_path / "g.db")
    c.execute("CREATE TABLE admissions (instance_id TEXT PRIMARY KEY, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT)")
    rows = [("a", "天", "human", '{"batch": "b1", "event": "e1"}', "t"),
            ("b", "地", "human", '{"batch": "b1"}', "t"),
            ("c", "人", "auto", None, "t"),
            ("d", "和", "human_revoked_20261223", None, "t")]
    c.executemany("INSERT INTO admissions VALUES (?,?,?,?,?)", rows)
    c.commit()
    return c


def _tsv(tmp_path, rows):
    p = tmp_path / "l.tsv"
    p.write_text("instance_id\tadmission_char\tclass\n" + "".join(f"{i}\t{c}\t{k}\n" for i, c, k in rows), encoding="utf-8")
    return p


def test_plan_skips_changed_and_non_ai_only(tmp_path):
    c = _db(tmp_path)
    p = _tsv(tmp_path, [("a", "天", "ai_only"), ("b", "X", "ai_only"), ("c", "人", "ai_only"), ("d", "和", "ai_only"),
                        ("zz", "?", "ai_only"), ("a", "天", "level_human")])
    ok, skip = F.plan(c, F._rows(p))
    assert [r["instance_id"] for r in ok] == ["a"]
    assert skip == {"char_changed": 1, "prov_auto": 1, "prov_human_revoked_20261223": 1, "not_in_db": 1}


def test_apply_and_revert_roundtrip(tmp_path):
    c = _db(tmp_path)
    ok, _ = F.plan(c, F._rows(_tsv(tmp_path, [("a", "天", "ai_only")])))
    before = c.execute("SELECT * FROM admissions WHERE instance_id='a'").fetchone()
    bk = tmp_path / "bk.jsonl"
    bk.write_text(json.dumps(ok[0], ensure_ascii=False) + "\n", encoding="utf-8")
    assert F.apply(c, ok, "auto") == 1
    prov, ev = c.execute("SELECT provenance, evidence FROM admissions WHERE instance_id='a'").fetchone()
    e = json.loads(ev)
    assert prov == "auto" and e["level"] == "ai" and e["prov_fix"] == "GM2-1223" and e["batch"] == "b1"
    assert F.revert(c, bk) == 1
    assert c.execute("SELECT * FROM admissions WHERE instance_id='a'").fetchone() == before


def test_main_dry_run_does_not_write(tmp_path, capsys):
    c = _db(tmp_path)
    c.close()
    lst = _tsv(tmp_path, [("a", "天", "ai_only")])
    assert F.main(["--db", str(tmp_path / "g.db"), "--list", str(lst)]) == 0
    assert "干跑" in capsys.readouterr().out
    assert sqlite3.connect(tmp_path / "g.db").execute("SELECT provenance FROM admissions WHERE instance_id='a'").fetchone()[0] == "human"


def test_auto_nolevel_only_adds_level(tmp_path):
    c = _db(tmp_path)
    c.execute("UPDATE admissions SET provenance='auto', evidence='{\"batch\": \"b1\"}' WHERE instance_id='a'")
    c.commit()
    ok, skip = F.plan(c, F._rows(_tsv(tmp_path, [("a", "天", "auto_nolevel"), ("d", "和", "auto_nolevel")])))
    assert [r["instance_id"] for r in ok] == ["a"] and skip == {"auto_nolevel_not_applicable": 1}
    assert F.apply(c, ok, "auto") == 1
    prov, ev = c.execute("SELECT provenance, evidence FROM admissions WHERE instance_id='a'").fetchone()
    assert prov == "auto" and json.loads(ev)["level"] == "ai" and "confirmed" not in json.loads(ev)


def test_restore_human_points_to_user_event(tmp_path):
    c = _db(tmp_path)
    c.execute("UPDATE admissions SET provenance='auto', evidence='{\"batch\": \"ai1\", \"event\": \"eai\"}' WHERE instance_id='a'")
    c.commit()
    p = tmp_path / "r.tsv"
    p.write_text("instance_id\tadmission_char\tclass\tevent\tbatch\tts\n"
                 "a\t天\trestore_human\tevt_user\tH-user\t2026-12-17T08:22:31Z\n"
                 "c\t人\trestore_human\t\t\t\n", encoding="utf-8")
    ok, skip = F.plan(c, F._rows(p))
    assert [r["instance_id"] for r in ok] == ["a"] and skip == {"restore_not_applicable": 1}
    bk = tmp_path / "bk.jsonl"
    bk.write_text(json.dumps(ok[0], ensure_ascii=False) + "\n", encoding="utf-8")
    assert F.apply(c, ok, "auto") == 1
    prov, ev = c.execute("SELECT provenance, evidence FROM admissions WHERE instance_id='a'").fetchone()
    e = json.loads(ev)
    assert prov == "human" and e["event"] == "evt_user" and e["batch"] == "H-user" and e["prev_event"] == "eai"
    assert e["level"] == "human" and e["prov_fix"] == "GM2-1223"
    assert F.revert(c, bk) == 1
    assert c.execute("SELECT provenance FROM admissions WHERE instance_id='a'").fetchone()[0] == "auto"


def test_level_only_adds_level_keeps_provenance_and_reverts(tmp_path):
    c = _db(tmp_path)
    p = tmp_path / "lv.tsv"
    p.write_text("instance_id\tadmission_char\tclass\na\t天\tset_level_human\nb\t地\tset_level_ai\nc\t人\tset_level_human\n", encoding="utf-8")
    c.execute("UPDATE admissions SET evidence='{\"level\": \"ai\"}' WHERE instance_id='b'")
    c.commit()
    ok, skip = F.plan(c, F._rows(p))
    assert [r["instance_id"] for r in ok] == ["a", "c"] and skip == {"level_not_applicable": 1}
    bk = tmp_path / "bk.jsonl"
    bk.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ok), encoding="utf-8")
    assert F.apply(c, ok, "auto") == 2
    prov, ev = c.execute("SELECT provenance, evidence FROM admissions WHERE instance_id='a'").fetchone()
    assert prov == "human" and json.loads(ev)["level"] == "human" and json.loads(ev)["batch"] == "b1"
    assert F.revert(c, bk) == 2
    assert "level" not in json.loads(c.execute("SELECT evidence FROM admissions WHERE instance_id='a'").fetchone()[0])
    assert json.loads(c.execute("SELECT evidence FROM admissions WHERE instance_id='b'").fetchone()[0]) == {"level": "ai"}
