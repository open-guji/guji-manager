"""`guji db asof`：本机人裁层钉到中心库某 rev（GM2 2026-12-01，起因史記 03 #20145/#20146 两臂间进了网站人裁）。"""
from __future__ import annotations

import json

import pytest

from guji_manager.datastore import asof
from guji_manager.datastore.workcopy import _partial_guard, read_state, write_state


class _Cur:
    def __init__(self, con):
        self.con, self.rows = con, []

    def execute(self, sql, params):
        self.rows = self.con.events if "FROM events" in sql else self.con.changes

    def fetchall(self):
        return list(self.rows)


class _Con:
    def __init__(self, events, changes):
        self.events, self.changes = events, changes

    def cursor(self):
        return _Cur(self)


def _ev(i):
    return json.dumps({"id": i, "kind": "confirm", "payload": {"v": "confirm"}}, ensure_ascii=False) + "\n"


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    (d / "feedback/events").mkdir(parents=True)
    (d / "feedback/events/a.jsonl").write_text(_ev("a1") + _ev("a2") + _ev("a3"), encoding="utf-8")
    (d / "feedback/events/new.jsonl").write_text(_ev("n1"), encoding="utf-8")
    write_state(d, rev=200, base={"feedback/events/a.jsonl": "x"})
    return d


def _con():
    # rev 100 之后：a3、n1 新插入；a2 改过（N 时就有）；bulk 一批不逐行；另有册 yaml 改了 2 条
    events = [("feedback/events/a.jsonl", "a2"), ("feedback/events/a.jsonl", "a3"), ("feedback/events/new.jsonl", "n1")]
    changes = [("events", "update", json.dumps(["feedback/events/a.jsonl", "a2"])),
               ("events", "insert", json.dumps(["feedback/events/a.jsonl", "a3"])),
               ("events", "insert", json.dumps({"bulk_rows": 1000})),
               ("books", "update", json.dumps(["03"])), ("books", "update", json.dumps(["04"]))]
    return _Con(events, changes)


def test_plan_splits_insert_update():
    p = asof.plan(_con(), "ws", 100)
    assert p["drop"] == {"feedback/events/a.jsonl": {"a3"}, "feedback/events/new.jsonl": {"n1"}}
    assert p["updated"] == 1 and p["other_changes"] == {"books": 2}


def test_apply_drops_rows_and_marks_state(data):
    out = asof.apply(data, asof.plan(_con(), "ws", 100))
    assert out["dropped_rows"] == 2 and out["files_touched"] == 1 and out["files_removed"] == 1
    assert out["updated_kept"] == 1 and out["state_rev"] == 200
    assert [json.loads(x)["id"] for x in (data / "feedback/events/a.jsonl").read_text(encoding="utf-8").splitlines()] == ["a1", "a2"]
    assert not (data / "feedback/events/new.jsonl").exists()
    st = read_state(data)
    assert st["as_of"]["rev"] == 100 and st["rev"] == 200 and st["base"] == {"feedback/events/a.jsonl": "x"}
    with pytest.raises(SystemExit, match="钉在中心库 rev 100"):
        _partial_guard(st, "push")


def test_apply_refuses_later_rev_after_earlier_pin(data):
    asof.apply(data, asof.plan(_con(), "ws", 100))
    with pytest.raises(SystemExit, match="补不回来"):
        asof.apply(data, {**asof.plan(_con(), "ws", 150), "rev": 150})


def test_partial_guard_untouched_without_pin():
    _partial_guard({"rev": 1}, "push")       # 不抛


# ── 任务单：db_pin 规整、交单缺省、执行方取 rev ──

def _norm(**kw):
    from guji_manager.jobs import spec as SP
    raw = {"kind": "rerun", "book": "03", "cv": "a" * 40, **kw}
    return SP.normalize(raw, resolve=lambda r: r)


def test_spec_db_pin_values():
    from guji_manager.jobs import spec as SP
    assert _norm(db_pin=123)["db_pin"] == 123
    assert "db_pin" not in _norm(db_pin=False) and "db_pin" not in _norm()
    assert _norm(db_pin="job", compare_to={"job": 5})["db_pin"] == "job"
    with pytest.raises(SP.SpecError):
        _norm(db_pin="job")
    with pytest.raises(SP.SpecError):
        _norm(db_pin=-1)
    assert SP.spec_hash(_norm(db_pin=1)) != SP.spec_hash(_norm(db_pin=2))
    assert SP.spec_hash(_norm()) == SP.spec_hash(_norm(db_pin=False))     # 不钉的老单指纹不变


def test_resolve_defaults():
    from guji_manager.jobs.cli import _resolve_db_pin
    r = {"kind": "rerun", "book": "03"}
    _resolve_db_pin(r, branch_rev=lambda b: 9)
    assert "db_pin" not in r                                   # 普通 rerun 不钉
    r = {"kind": "ab", "book": "03", "compare_to": "main"}
    _resolve_db_pin(r, branch_rev=lambda b: 9)
    assert r["db_pin"] == 9
    r = {"kind": "ab", "book": "03", "compare_to": {"job": 7}, "env": {"GUJI_DATA_BRANCH": "exp/GUJI-1-x"}}
    _resolve_db_pin(r, job_spec=lambda j: {"db_pin": 50, "env": {"GUJI_DATA_BRANCH": "exp/GUJI-1-x"}})
    assert r["db_pin"] == 50                                   # 对照单钉了：同分支跟它
    r = {"kind": "rerun", "book": "03", "compare_to": {"job": 7}}
    _resolve_db_pin(r, job_spec=lambda j: {"kind": "rerun"})
    assert r["db_pin"] == "job"                                # 对照单没钉：跑时取它拉到的 rev
    r = {"kind": "ab", "book": "03", "compare_to": "main", "db_pin": False}
    _resolve_db_pin(r, branch_rev=lambda b: 9)
    assert r["db_pin"] is False                                # --no-db-pin


def _runner(spec, results):
    from guji_manager.jobs.runner import Job as Runner
    r = Runner.__new__(Runner)
    r.spec = spec
    r.db = lambda fn, *a, **kw: results
    return r


def test_runner_pin_rev_from_compare_job():
    from guji_manager.jobs.runner import StageError
    r = _runner({"db_pin": "job", "compare_to": {"job": 7}}, [{"name": "db_snapshot", "data": json.dumps({"rev": 1937954, "as_of": None})}])
    assert r.pin_rev() == 1937954
    r = _runner({"db_pin": "job", "compare_to": {"job": 7}}, [{"name": "db_snapshot", "data": {"rev": 99, "as_of": 80}}])
    assert r.pin_rev() == 80
    r = _runner({"db_pin": "job", "compare_to": {"job": 7}}, [])
    with pytest.raises(StageError):
        r.pin_rev()
    assert _runner({}, []).pin_rev() is None and _runner({"db_pin": 5}, []).pin_rev() == 5
