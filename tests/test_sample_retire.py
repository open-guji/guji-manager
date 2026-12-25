

def test_retire_db_on_glyph_db(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "g.db")
    c.executescript("""
    CREATE TABLE glyphs (glyph_id INTEGER PRIMARY KEY, edition_tag TEXT, char TEXT, n_confirmed INTEGER);
    CREATE TABLE exemplars (glyph_id INTEGER, instance_id TEXT, role TEXT, added_at TEXT);
    CREATE TABLE admissions (instance_id TEXT PRIMARY KEY, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT);
    CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT, PRIMARY KEY (instance_id, at));
    INSERT INTO glyphs VALUES (1,'e','為',2);
    INSERT INTO exemplars VALUES (1,'a','seed','t'),(1,'b','seed','t');
    INSERT INTO admissions VALUES ('a','為','auto','{}','t'),('b','為','human','{}','t');
    """)
    from guji_manager.ops import sample_retire as R
    out = R.retire_db(c, {"a", "b", "zz"}, "bt", date="20261223", now="2026-12-23T00:00:00+00:00")
    assert out == {"exemplars_removed": 2, "admissions_changed": 1, "missing_in_exemplars": ["zz"]}
    assert c.execute("SELECT count(*) FROM exemplars").fetchone()[0] == 0
    assert c.execute("SELECT n_confirmed FROM glyphs").fetchone()[0] == 0
    assert dict(c.execute("SELECT instance_id, provenance FROM admissions")) == {"a": "auto", "b": "human_revoked_20261223"}
    assert c.execute("SELECT reason FROM evictions WHERE instance_id='a'").fetchone()[0] == "只退样本 bt"


def test_retire_db_exact_instance_id_no_v2_03_normalisation(tmp_path):
    """v2:03:5:2:17（好）与 v2:3:5:2:17（坏）是同格两条，只退一条不许误伤另一条。"""
    import sqlite3
    c = sqlite3.connect(tmp_path / "g.db")
    c.executescript("""
    CREATE TABLE glyphs (glyph_id INTEGER PRIMARY KEY, edition_tag TEXT, char TEXT, n_confirmed INTEGER);
    CREATE TABLE exemplars (glyph_id INTEGER, instance_id TEXT, role TEXT, added_at TEXT);
    CREATE TABLE admissions (instance_id TEXT PRIMARY KEY, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT);
    CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT, PRIMARY KEY (instance_id, at));
    INSERT INTO glyphs VALUES (1,'e','億',2);
    INSERT INTO exemplars VALUES (1,'v2:03:5:2:17','seed','t'),(1,'v2:3:5:2:17','seed','t');
    INSERT INTO admissions VALUES ('v2:03:5:2:17','億','human','{}','t'),('v2:3:5:2:17','億','human','{}','t');
    """)
    from guji_manager.ops import sample_retire as R
    R.retire_db(c, {"v2:3:5:2:17"}, "bt", date="20261223", now="2026-12-23T00:00:00+00:00")
    assert [r[0] for r in c.execute("SELECT instance_id FROM exemplars")] == ["v2:03:5:2:17"]
    assert dict(c.execute("SELECT instance_id, provenance FROM admissions"))["v2:03:5:2:17"] == "human"


def test_retire_db_keep_provenance(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "g.db")
    c.executescript("""
    CREATE TABLE glyphs (glyph_id INTEGER PRIMARY KEY, edition_tag TEXT, char TEXT, n_confirmed INTEGER);
    CREATE TABLE exemplars (glyph_id INTEGER, instance_id TEXT, role TEXT, added_at TEXT);
    CREATE TABLE admissions (instance_id TEXT PRIMARY KEY, char TEXT, provenance TEXT, evidence TEXT, admitted_at TEXT);
    CREATE TABLE evictions (instance_id TEXT, char TEXT, reason TEXT, at TEXT, PRIMARY KEY (instance_id, at));
    INSERT INTO glyphs VALUES (1,'e','刺',1);
    INSERT INTO exemplars VALUES (1,'x','seed','t');
    INSERT INTO admissions VALUES ('x','刺','human','{}','t');
    """)
    from guji_manager.ops import sample_retire as R
    out = R.retire_db(c, {"x"}, "bt", keep_provenance=True)
    assert out["admissions_changed"] == 0
    assert c.execute("SELECT provenance FROM admissions").fetchone()[0] == "human"
    assert c.execute("SELECT count(*) FROM exemplars").fetchone()[0] == 0
