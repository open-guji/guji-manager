"""自动重算 W0：重算账状态机、排除名单、status 只读口、开关缺省关（GM2 12-03）。"""
from __future__ import annotations

import json
import sqlite3

import pytest

from guji_manager import recompute as R
from guji_manager.recompute import cli as C
from guji_manager.recompute import gates as G
from guji_manager.recompute import ledger as L
from guji_manager.recompute.model import GateResult


class _Cur:
    def __init__(self, c):
        self.c, self.description, self._r = c, None, []

    def execute(self, sql, params=()):
        cur = self.c.execute(sql.replace("%s", "?"), tuple(params or ()))
        self.description = cur.description
        self._r = cur.fetchall()
        return self

    def fetchall(self):
        return self._r


class _Conn:
    """d1conn 的形状（%s 占位、cursor/execute/commit），底下是 sqlite。"""
    def __init__(self):
        self.c = sqlite3.connect(":memory:")

    def cursor(self):
        return _Cur(self.c)

    def execute(self, sql, params=()):
        return _Cur(self.c).execute(sql, params)

    def commit(self):
        self.c.commit()


@pytest.fixture
def conn():
    c = _Conn()
    L.create_tables(c)
    return c


def test_level_default_off(monkeypatch):
    monkeypatch.delenv(R.LEVEL_ENV, raising=False)
    assert R.level() == "off" and not R.at_least("A")
    monkeypatch.setenv(R.LEVEL_ENV, "b")
    assert R.level() == "B" and R.at_least("A") and not R.at_least("C")
    monkeypatch.setenv(R.LEVEL_ENV, "D")          # 写错（含不存在的 D 级）一律当关
    assert R.level() == "off"


def _new(conn, vol="026"):
    return L.new_run(ws="qtw", book="995ejelvk0", vol=vol, pages=[51, 3, 51], from_step="row_segment", level="A",
                     rev_from=10, rev_to=20, event_ids=["e1"], recipe_job=21792, by="t", conn=conn)


def test_run_state_machine(conn):
    rid = _new(conn)
    row = L.latest("qtw", "026", conn=conn)
    assert json.loads(row["pages"]) == [3, 51] and row["state"] == "planned"
    with pytest.raises(L.BadTransition):          # 一册同时只许一个
        _new(conn)
    with pytest.raises(L.BadTransition):          # 不能跳步
        L.advance(rid, "promoted", conn=conn)
    L.advance(rid, "submitted", job_id=1, conn=conn)
    L.advance(rid, "submitted", job_id=2, retries=1, conn=conn)   # 环境类失败重交
    L.advance(rid, "ran", candidate_tag="cv-x", conn=conn)
    for v in (None, 3):                           # 作废数没实算或不为 0：不能过闸
        with pytest.raises(L.BadTransition):
            L.advance(rid, "gated", voids_cells=v, conn=conn)
    with pytest.raises(L.BadTransition):          # stopped 要闸名和原因
        L.advance(rid, "stopped", stop_reason="x", conn=conn)
    L.advance(rid, "stopped", stop_gate="voids", stop_reason="作废 3 格", voids_cells=3, voids_fp="fp",
              gates=[{"name": "voids", "ok": False}], conn=conn)
    row = L.latest("qtw", "026", conn=conn)
    assert row["state"] == "stopped" and json.loads(row["gates"])[0]["name"] == "voids"
    assert L.busy("qtw", "026", conn=conn) is None
    with pytest.raises(L.BadTransition):          # 终态不再动
        L.advance(rid, "submitted", conn=conn)
    rid2 = _new(conn)                             # 停了可以再开
    L.advance(rid2, "submitted", conn=conn)
    L.advance(rid2, "ran", conn=conn)
    L.advance(rid2, "gated", voids_cells=0, conn=conn)
    L.advance(rid2, "promoted", promoted_at="t", conn=conn)
    assert L.status("qtw", "026", conn=conn)["status"] == "busy"     # 标了 main 还没 land 完仍算 busy（GM4）


def test_db_one_per_vol_index(conn):
    _new(conn, "001")
    with pytest.raises(sqlite3.IntegrityError):   # 绕过 busy() 直接插，库层部分唯一索引兜住
        conn.execute(f'INSERT INTO {L.RUNS} ("run_id","ws","book","vol","pages","from_step","level","rev_from",'
                     '"rev_to","state","created_at","updated_at") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                     ("x", "qtw", "b", "001", "[]", "row_segment", "A", 1, 2, "submitted", "t", "t"))
    with pytest.raises(sqlite3.IntegrityError):   # 六态都算进行中：promoted 也不许并存
        conn.execute(f'INSERT INTO {L.RUNS} ("run_id","ws","book","vol","pages","from_step","level","rev_from",'
                     '"rev_to","state","created_at","updated_at") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                     ("y", "qtw", "b", "001", "[]", "row_segment", "A", 1, 2, "promoted", "t", "t"))
    with pytest.raises(sqlite3.IntegrityError):   # state CHECK
        conn.execute(f'UPDATE {L.RUNS} SET "state" = %s', ("done",))


def test_status_exclude_cursor(conn):
    assert L.status("qtw", "001", conn=conn) == {"status": "idle"}
    _new(conn, "001")
    st = L.status("qtw", "001", conn=conn)
    assert st["status"] == "busy" and st["state"] == "planned" and st["since"]
    L.exclude_add("qtw", "995ejelvk0", "026", "随 v0.10.32 升钉", by="QTW", conn=conn)
    assert L.status("qtw", "026", conn=conn)["status"] == "excluded"
    with pytest.raises(ValueError):               # 同册只一条生效
        L.exclude_add("qtw", "995ejelvk0", "026", "再登", by="QTW", conn=conn)
    L.exclude_add("qtw", "995ejelvk0", "036", "到期了", by="QTW", expires_at="2000-01-01T00:00:00Z", conn=conn)
    assert L.status("qtw", "036", conn=conn)["status"] == "idle"     # 过期不算
    L.exclude_add("qtw", "995ejelvk0", "036", "新登", by="QTW", conn=conn)   # 过期的让位
    assert L.exclude_rm("qtw", "026", by="QTW", resume_rev=99, conn=conn) == 1
    assert L.status("qtw", "026", conn=conn)["status"] == "idle" and L.resume_rev("qtw", "026", conn=conn) == 99
    with pytest.raises(ValueError):
        L.exclude_add("qtw", "b", "040", "", by="x", conn=conn)
    assert L.cursor_get("qtw", conn=conn) is None
    L.cursor_set("qtw", 100, conn=conn)
    L.cursor_set("qtw", 120, conn=conn)
    assert L.cursor_get("qtw", conn=conn) == 120
    with pytest.raises(ValueError):               # 游标只往前
        L.cursor_set("qtw", 110, conn=conn)


def test_no_approve_voids_path_in_recompute():
    """自动流程任何级别都不带作废指纹（CV0 12-03 ③）：recompute/ 源码里不许出现 approve_voids／approve-voids。"""
    import pathlib
    root = pathlib.Path(R.__file__).parent
    hits = [p.name for p in root.glob("*.py")
            if "approve_voids" in p.read_text(encoding="utf-8").lower().replace("-", "_")
            or "guji_approve_voids" in p.read_text(encoding="utf-8").lower()]
    assert hits == []


def test_cli_status_unknown_when_db_down(monkeypatch, capsys):
    def boom(*a, **k):
        raise OSError("连不上")
    monkeypatch.setattr(L, "status", boom)
    assert C.main(["status", "qtw", "001"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "unknown"


def test_cli_status_json(monkeypatch, capsys):
    monkeypatch.setattr(L, "status", lambda b, v: {"status": "idle"})
    assert C.main(["status", "qtw", "001", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "idle"}


def test_gates_passed_needs_all_seven():
    ok = [GateResult(g, True) for g in G.GATES]
    assert G.passed(ok)
    assert not G.passed(ok[:-1])
    assert not G.passed(ok[:-1] + [GateResult("pending", False, "超阈值")])


def test_registered_under_step2():
    from guji_manager import steps
    assert "recompute" in steps.STEPS["pipeline"][2] and "recompute" in steps.PASSTHROUGH


def test_loop_plan_only_filters_excluded_and_busy(conn, monkeypatch):
    """W6：A 级只出单：没游标的工作区跳过；排除名单、进行中的册不出单；不写账、不动游标。"""
    from guji_manager.recompute import loop, plan, triggers
    from guji_manager.recompute.model import PlannedJob, Recipe
    monkeypatch.setenv(R.LEVEL_ENV, "A")
    assert loop.once(books=["qtw"], conn=conn)["books"][0]["skip"].startswith("没有游标")
    L.cursor_set("qtw", 100, conn=conn)
    L.exclude_add("qtw", "b", "026", "升钉", by="t", conn=conn)
    _new(conn, "002")
    seen = {}
    monkeypatch.setattr(triggers, "since", lambda ws, rev, conn=None: seen.setdefault("rev", rev) and [])

    def fake_group(trig, now=None):
        mk = lambda v: PlannedJob("b", v, [1], "row_segment", True, Recipe(v, "m", 7), [], 100, 110)  # noqa: E731
        return [mk("001"), mk("002"), mk("026")]
    monkeypatch.setattr(plan, "group", fake_group)
    monkeypatch.setattr(plan, "submit_argv", lambda j: ["job", "submit", j.vol])
    res = loop.once(books=["qtw"], conn=conn)["books"][0]
    assert seen["rev"] == 100
    assert [j["vol"] for j in res["jobs"]] == ["001"] and res["jobs"][0]["submit_argv"] == ["job", "submit", "001"]
    assert {s["vol"] for s in res["skipped"]} == {"002", "026"}
    assert L.cursor_get("qtw", conn=conn) == 100 and L.latest("qtw", "001", conn=conn) is None


def test_loop_off_does_nothing_live(monkeypatch):
    from guji_manager.recompute import loop
    monkeypatch.delenv(R.LEVEL_ENV, raising=False)
    assert "什么都不做" in loop.once(books=["qtw"], dry=False)["note"]
