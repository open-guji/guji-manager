"""同书零碎单页重跑合并成多页一单（jobs/merge_pages.py）。"""
from __future__ import annotations

import pytest

from guji_manager.jobs import d1, merge_pages as MP, store as S
from guji_manager._cv import jobs_spec as SP


class _DB:
    def __init__(self, conn):
        self.conn = conn

    def __call__(self, fn, *a, **kw):
        return fn(self.conn, *a, **kw)


@pytest.fixture()
def db():
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    yield _DB(c)
    c.close()


def _spec(pages, **kw):
    return SP.normalize({"kind": "rerun", "book": "vol01", "cv": "a" * 40, "cv_ref": "v0.10.38", "ws_glob": "988g89tszv-*",
                         "steps": {"from": "row_segment"}, "pages": pages, **kw})


def _submit(db, spec):
    spec, info = MP.merge_into_queued(db, S, spec, by="T")
    return spec, info, db(S.submit, spec, SP.spec_hash(spec), by="T", why="t")


def test_format_parse():
    assert MP.parse_pages("3-5,9,4") == {3, 4, 5, 9}
    assert MP.format_pages({9, 3, 4, 5, 11, 10}) == "3-5,9-11"


def test_merge_into_queued(db):
    _, i1, r1 = _submit(db, _spec("12"))
    assert i1 is None and r1["status"] == "queued"
    s2, i2, r2 = _submit(db, _spec("30"))
    assert i2 == {"id": r1["id"], "old_pages": "12", "new_pages": "12,30", "changed": True}
    assert r2["status"] == "duplicate" and r2["duplicate_of"] == r1["id"]
    j = db(S.get, r1["id"])
    assert j["spec"]["pages"] == "12,30" and j["spec_hash"] == SP.spec_hash(s2)
    assert "并入第 30 页" in db(S.detail, r1["id"])["events"][-1]["msg"]
    _, i3, r3 = _submit(db, _spec("13"))                  # 相邻页合成区间
    assert i3["new_pages"] == "12-13,30"
    _, i4, r4 = _submit(db, _spec("12"))                  # 已含：不改库，记 duplicate
    assert i4["changed"] is False and r4["duplicate_of"] == r1["id"]
    assert len(db(S.list_jobs, status=["queued"])) == 1


def test_merge_ignores_why(db):
    """why 每次交单都不同（QTW 逐条写页号说明），不能挡合并（T25：命中数 0 的原因之一）。"""
    _, _, r1 = _submit(db, _spec("12", why="027 p12 钉列补跑"))
    _, i2, r2 = _submit(db, _spec("30", why="027 p30 钉列补跑"))
    assert i2 and i2["new_pages"] == "12,30" and r2["status"] == "duplicate" and r2["duplicate_of"] == r1["id"]


def test_not_merged(db):
    _, _, r1 = _submit(db, _spec("12"))
    for other in (_spec("5", cv_ref="v0.10.37"), _spec("5", params={"x": 1}), _spec("all"),
                  _spec("5", steps={"from": "glyph_match"}), SP.normalize({**_spec("5"), "book": "vol02"})):
        s, info, r = _submit(db, other)
        assert info is None and r["status"] == "queued" and r["id"] != r1["id"]


def test_running_or_claimed_not_merged(db):
    _, _, r1 = _submit(db, _spec("12"))
    db.conn.batch([("UPDATE job SET status='running', attempts=1 WHERE id=?", [r1["id"]])])
    _, info, r2 = _submit(db, _spec("30"))
    assert info is None and r2["status"] == "queued"


def test_off_switch(db, monkeypatch):
    _submit(db, _spec("12"))
    monkeypatch.setenv("GUJI_NO_MERGE_PAGES", "1")
    with pytest.raises(SystemExit) as e:                       # 12-27 环境口已删：旧变量还设着＝报错并说明新用法
        _submit(db, _spec("30"))
    assert "--no-merge-pages" in str(e.value)
