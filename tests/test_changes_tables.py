"""changes 分表：表名函数、语句（与 Worker worker/test/changestable.test.ts 共用同一组 VECTORS，改一边必须改另一边）。"""
import re

import pytest

from guji_manager.datastore import changes_tables as ct

VECTORS = {
    "96mid1ogzk": "ch_96mid1ogzk_79d644",
    "corpus-base": "ch_corpus_base_5eef63",
    "corpus_base": "ch_corpus_base_1e3c24",
    "glyphlib-wyg-v1": "ch_glyphlib_wyg_v1_7a56a4",
    "group-wyg": "ch_group_wyg_c0664f",
    "Abc.d_e-f": "ch_abc_d_e_f_0d836b",
    "a": "ch_a_86f7e4",
}


@pytest.mark.parametrize("ws,name", sorted(VECTORS.items()))
def test_vectors(ws, name):
    assert ct.changes_table(ws) == name
    assert ct.is_changes_table(name)


def test_no_collision_between_dash_and_underscore():
    assert ct.changes_table("corpus-base") != ct.changes_table("corpus_base")


@pytest.mark.parametrize("bad", ["", None, "x y", "a;drop table b", "../x", "-a", "a" * 65, "中文"])
def test_bad_ws(bad):
    with pytest.raises(ValueError):
        ct.changes_table(bad)


def test_table_chars_are_sql_safe():
    for ws in VECTORS:
        assert re.fullmatch(r"[a-z0-9_]+", ct.changes_table(ws))


def test_statements_reject_foreign_names():
    for bad in ("changes", "ch_x", "ch_a_zzzzzz", "ch_a_86f7e4; DROP TABLE x"):
        with pytest.raises(ValueError):
            ct.create_stmt(bad)
        with pytest.raises(ValueError):
            ct.insert_sql(bad)


def test_create_stmt_has_only_rev_primary_key():
    sql = ct.create_stmt(ct.changes_table("96mid1ogzk"))
    assert "rev INTEGER PRIMARY KEY" in sql and "INDEX" not in sql and sql.count("PRIMARY KEY") == 1


def test_rev_guard_and_bump_run_in_sqlite():
    import sqlite3
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE db_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                     "CREATE TABLE _guard (ok INTEGER NOT NULL);")
    db.execute(ct.rev_bump_sql(), ("100",))
    db.execute(ct.rev_guard_sql(), (100,))                      # 相等：不写
    assert db.execute("SELECT count(*) FROM _guard").fetchone()[0] == 0
    with pytest.raises(sqlite3.IntegrityError):                 # 不等：整批失败
        db.execute(ct.rev_guard_sql(), (99,))
    db.execute(ct.rev_bump_sql(), ("120",))
    assert db.execute("SELECT value FROM db_meta WHERE key='rev_head'").fetchone()[0] == "120"
    t = ct.changes_table("x1")
    db.execute(ct.create_stmt(t)); db.execute(ct.create_stmt(t))   # IF NOT EXISTS
    db.execute(ct.insert_sql(t), (101, 1, "pending_items", "insert", "x1", '["a",1]', None, "sha"))
    assert db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ct.insert_sql(t), (101, 1, "pending_items", "insert", "x1", '["a",1]', None, "sha"))
