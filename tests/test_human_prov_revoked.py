"""human_revoked_<日期>（刻例退样本，方案 C）不是人裁：所有「以 human 开头」的判断都走 is_human_prov／HUMAN_PROV_SQL。"""
import sqlite3

import pytest

from guji_manager.clustering.glyph_ledger import _prov_class
from guji_manager.feedback.levels import HUMAN_PROV_SQL, is_human_prov

CASES = [("human", True), ("human_stale_x", True), ("human_revoked_20261222", False), ("auto", False), (None, False), ("", False)]


@pytest.mark.parametrize("p,want", CASES)
def test_is_human_prov(p, want):
    assert is_human_prov(p) is want


@pytest.mark.parametrize("p,want", CASES)
def test_prov_class(p, want):
    assert (_prov_class(p) == "human") is want


@pytest.mark.parametrize("book", ["史記", "脉经"])   # 两本书各放一行人裁、一行已退样本、一行机器：只有人裁被选中
def test_sql_fragment(book):
    c = sqlite3.connect(":memory:")
    c.execute("create table admissions(instance_id, provenance, book)")
    c.executemany("insert into admissions values(?,?,?)",
                  [("a", "human", book), ("b", "human_revoked_20261222", book), ("c", "auto", book), ("d", "human_stale_1", book)])
    got = {r[0] for r in c.execute("select instance_id from admissions where " + HUMAN_PROV_SQL.format(col="provenance") + " and book=?", (book,))}
    assert got == {"a", "d"}
    mach = {r[0] for r in c.execute("select instance_id from admissions where NOT (" + HUMAN_PROV_SQL.format(col="provenance") + ") and book=?", (book,))}
    assert mach == {"b", "c"}
