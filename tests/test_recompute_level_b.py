"""自动重算 B 级（W6 后半，GM2 12-05）：写账→交单→跟单→交书线；游标只越过处理掉的事件；环境类失败重交 ≤2。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_recompute_w0 import _Conn

from guji_manager import recompute as R
from guji_manager.recompute import ledger as L
from guji_manager.recompute import loop, plan, triggers
from guji_manager.recompute.model import PlannedJob, Recipe, Trigger


@pytest.fixture
def conn(monkeypatch):
    c = _Conn()
    L.create_tables(c)
    for name in ("cursor_get", "cursor_set", "cursor_updated_at", "decision_ids_seen", "excluded", "busy", "runs_in", "new_run", "advance", "ensure"):
        f = getattr(L, name)
        if name == "ensure":
            monkeypatch.setattr(L, name, lambda conn=None, _f=f: _f(c))
        else:
            monkeypatch.setattr(L, name, lambda *a, _f=f, **k: _f(*a, **{**k, "conn": c}))
    return c


class _Jobs:
    def __init__(self):
        self.job, self.packs = {}, {}

    def q(self, sql, params):
        jid = params[0]
        if "FROM job" in sql:
            return [self.job[jid]] if jid in self.job else []
        return [{"name": self.packs[jid]}] if jid in self.packs else []


def _t(vol, page, rev):
    return Trigger(book="qtw", vol=vol, page=page, step="row_segment", kind="manual_cells", rev=rev,
                   event_id=f"{vol}:{page}:1", force=True)


def _setup(monkeypatch, trig, held_vols=(), bad=()):
    def fake_scan(c, ws, after, upto=None, *, exclude=None, **k):
        return SimpleNamespace(triggers=[t for t in trig if t.rev > after], rev_from=after, rev_to=200,
                               skipped={}, leftovers=[], notes=[])
    monkeypatch.setattr(triggers, "scan", fake_scan)
    monkeypatch.setattr(triggers, "rev_times", lambda *a, **k: {})

    def fake_group(ts, *, held=None, busy=None, rev_from=None, rev_to=None, **k):
        out = []
        for v in sorted({t.vol for t in ts}):
            if busy("qtw", v):
                held[("qtw", v)] = "busy"
                continue
            if v in held_vols:
                held[("qtw", v)] = "静默"
                continue
            mine = [t for t in ts if t.vol == v]
            r = Recipe(v, f"main-{v}", 7, problems=["配方漂移"] if v in bad else [])
            out.append(PlannedJob("qtw", v, sorted({t.page for t in mine}), "row_segment", True, r, mine,
                                  rev_from, rev_to))
        return out
    monkeypatch.setattr(plan, "group", fake_group)
    monkeypatch.setattr(plan, "command", lambda j: "guji job submit")


def test_b_submits_records_and_moves_cursor(conn, monkeypatch):
    monkeypatch.setenv(R.LEVEL_ENV, "B")
    L.cursor_set("qtw", 100)
    _setup(monkeypatch, [_t("001", 5, 110), _t("002", 7, 120), _t("003", 9, 130), _t("004", 1, 150)],
           held_vols={"003"}, bad={"002"})
    sent = []

    def fake_submit(j):
        sent.append(j.vol)
        return (None, "✗ 铺底包不在") if j.vol == "004" else (500 + len(sent), "已排队")
    res = loop.once(books=["qtw"], dry=False, conn=object(), submit_fn=fake_submit, jobs_conn=_Jobs())["books"][0]
    assert sent == ["001", "004"]                          # 配方不过的 002 不交
    st = {d["vol"]: d["state"] for d in res["done"]}
    assert st == {"001": "submitted", "002": "stopped", "004": "stopped"}
    assert L.busy("qtw", "001")["job_id"] == 501 and L.busy("qtw", "002") is None
    assert L.latest("qtw", "002", conn=conn)["stop_gate"] == "recipe"
    assert L.latest("qtw", "004", conn=conn)["stop_gate"] == "submit"
    assert res["held_vols"] == ["003"] and L.cursor_get("qtw") == 129      # 停在静默册最早事件之前
    assert "_trig" not in res


def test_b_track_handoff_retry_and_fail(conn, monkeypatch):
    monkeypatch.setenv(R.LEVEL_ENV, "B")
    L.cursor_set("qtw", 300)
    _setup(monkeypatch, [])
    J = _Jobs()
    ids = {}
    for v, jid in (("001", 11), ("002", 12), ("003", 13), ("004", 14)):
        rid = L.new_run(ws="qtw", book="qtw", vol=v, pages=[1], from_step="row_segment", level="B",
                        rev_from=1, rev_to=2)
        L.advance(rid, "submitted", job_id=jid)
        ids[v] = rid
    J.job = {11: {"status": "succeeded", "error": None}, 12: {"status": "running", "error": None},
             13: {"status": "failed", "error": "环境：连不上中心库"}, 14: {"status": "failed", "error": "配置错"}}
    J.packs = {11: "cand-001"}
    monkeypatch.setattr(loop, "changed_cells", lambda *a: None)     # 核不了：照旧交书线
    monkeypatch.setattr(loop, "_resubmitter", lambda ws_path=None: (lambda r: (99, "已排队 #99")))
    res = loop.once(books=["qtw"], dry=False, conn=object(), submit_fn=None, jobs_conn=J)["books"][0]
    got = {d["vol"]: d["state"] for d in res["tracked"]}
    assert got == {"001": "ran", "003": "resubmitted", "004": "stopped"}
    r1 = L.latest("qtw", "001", conn=conn)
    assert r1["state"] == "stopped" and r1["stop_gate"] == "handoff" and r1["candidate_tag"] == "cand-001"
    assert L.busy("qtw", "002")["state"] == "submitted"
    r3 = L.busy("qtw", "003")
    assert r3["job_id"] == 99 and r3["retries"] == 1
    assert L.latest("qtw", "004", conn=conn)["stop_gate"] == "job"
    # 环境类重交满 2 次就停
    J.job[99] = {"status": "failed", "error": "环境（瞬时）：超时"}
    L.advance(ids["003"], "submitted", job_id=99, retries=2)
    loop.once(books=["qtw"], dry=False, conn=object(), submit_fn=None, jobs_conn=J)
    assert L.latest("qtw", "003", conn=conn)["stop_gate"] == "job"


def test_b_nochange_not_handed_off(conn, monkeypatch):
    monkeypatch.setenv(R.LEVEL_ENV, "B")
    L.cursor_set("qtw", 300)
    _setup(monkeypatch, [])
    J = _Jobs()
    for v, jid in (("001", 11), ("002", 12)):
        rid = L.new_run(ws="qtw", book="qtw", vol=v, pages=[5, 7], from_step="glyph_match", level="B",
                        rev_from=1, rev_to=2, base_tag=f"main-{v}")
        L.advance(rid, "submitted", job_id=jid)
    J.job = {11: {"status": "succeeded", "error": None}, 12: {"status": "succeeded", "error": None}}
    J.packs = {11: "cand-001", 12: "cand-002"}
    seen = []

    def fake(ws, vol, pages, base, cand):
        seen.append((vol, pages, base, cand))
        return [] if vol == "001" else [("002:5:1:1", ("巾", False), ("也", True))]
    monkeypatch.setattr(loop, "changed_cells", fake)
    res = loop.once(books=["qtw"], dry=False, conn=object(), submit_fn=None, jobs_conn=J)["books"][0]
    assert seen == [("001", [5, 7], "main-001", "cand-001"), ("002", [5, 7], "main-002", "cand-002")]
    assert L.latest("qtw", "001", conn=conn)["stop_gate"] == "nochange"
    r2 = L.latest("qtw", "002", conn=conn)
    assert r2["stop_gate"] == "handoff" and "1 格有变" in r2["stop_reason"]
    assert {d["vol"]: d["changed"] for d in res["tracked"]} == {"001": 0, "002": 1}


def test_nochange_compares_decide_pages(monkeypatch):
    from guji_manager.recompute import nochange as N
    packs = {"A": {5: {"x:5:1:1": ("巾", False)}}, "B": {5: {"x:5:1:1": ("也", True)}}, "C": {5: {"x:5:1:1": ("巾", False)}}}
    monkeypatch.setattr(N, "_pages", lambda ws, vol, label, pages, src=None: packs.get(label))
    assert N.changed_cells("w", "x", [5], "A", "C") == []
    assert N.changed_cells("w", "x", [5], "A", "B") == [("x:5:1:1", ("巾", False), ("也", True))]
    assert N.changed_cells("w", "x", [5], "A", "Z") is None and N.changed_cells("w", "x", [5], None, "B") is None


def test_c_not_ready_and_dry_never_writes(conn, monkeypatch):
    monkeypatch.setenv(R.LEVEL_ENV, "C")
    L.cursor_set("qtw", 100)
    _setup(monkeypatch, [_t("001", 5, 110)])
    with pytest.raises(NotImplementedError):
        loop.once(books=["qtw"], dry=False, conn=object())
    res = loop.once(books=["qtw"], dry=True, conn=object(), submit_fn=lambda j: pytest.fail("dry 不许交单"))
    assert res["books"][0]["jobs"][0]["vol"] == "001" and L.cursor_get("qtw") == 100
    assert L.latest("qtw", "001", conn=conn) is None


def test_submit_parses_queue_dup_and_refusal():
    j = PlannedJob("qtw", "001", [5], "row_segment", True, Recipe("001", "main-001", 7, cv="abc"), [], 1, 2)
    seen = []
    assert loop.submit(j, cmd=lambda a: (seen.append(a), print("已排队 #321：…"))) [0] == 321
    assert seen[0][:2] == ["submit", "--book-id"] and "--again" not in seen[0]
    assert loop.submit(j, again=True, cmd=lambda a: print("= #5 与 #4（succeeded）同一配置"))[0] == 4

    def refuse(a):
        raise SystemExit("✗ 铺底包不在")
    jid, msg = loop.submit(j, cmd=refuse)
    assert jid is None and "铺底包不在" in msg


def test_next_cursor_forward_only():
    ts = [_t("001", 1, 110), _t("002", 1, 120)]
    assert loop.next_cursor(100, 200, ts, set()) == 200
    assert loop.next_cursor(100, 200, ts, {"002"}) == 119
    assert loop.next_cursor(150, 200, ts, {"001"}) == 150


def test_scope_env(monkeypatch):
    monkeypatch.setenv(loop.VOLS_ENV, "qtw:001-003,010;x:01")
    assert loop.vols_from_env() == {"qtw": {"001", "002", "003", "010"}, "x": {"01"}}
    monkeypatch.delenv(loop.VOLS_ENV)
    assert loop.vols_from_env() == {}
    monkeypatch.setenv(loop.KINDS_ENV, "all")
    assert loop.kinds_from_env() == triggers.ALL_KINDS
    monkeypatch.delenv(loop.KINDS_ENV)
    assert loop.kinds_from_env() == triggers.DEFAULT_KINDS


def test_out_of_scope_vol_skipped_cursor_passes(conn, monkeypatch):
    monkeypatch.setenv(R.LEVEL_ENV, "B")
    monkeypatch.setenv(loop.VOLS_ENV, "qtw:001-060")
    L.cursor_set("qtw", 100)
    _setup(monkeypatch, [_t("001", 5, 110), _t("070", 7, 120)])
    res = loop.once(books=["qtw"], dry=False, conn=object(), submit_fn=lambda j: (7, "已排队"),
                    jobs_conn=_Jobs())["books"][0]
    assert [d["vol"] for d in res["done"]] == ["001"]
    assert {"vol": "070", "why": "不在自动重算试点范围（GUJI_RECOMPUTE_VOLS）"} in res["skipped"]
    assert L.cursor_get("qtw") == 200


def test_old_cv_uses_old_decide_step_name():
    old = Recipe("057", "cv0.9.4-c83-g-a84863-k13-qtw057-v96", 7, cv="c4ca")
    new = Recipe("057", "cv0.10.32-b37-g-x-k13-qtw057", 7, cv="d00d")
    assert plan.step_for("char_decide", old) == "seed_admit"
    assert plan.step_for("char_decide", new) == "char_decide"
    assert plan.step_for("row_segment", old) == "row_segment"
    j = PlannedJob("qtw", "057", [13], "char_decide", True, old, [], 1, 2)
    a = plan.submit_argv(j)
    assert a[a.index("--from") + 1] == "seed_admit" and plan.spec(j)["steps"]["from"] == "seed_admit"


def test_decision_ids_seen_and_since(conn, monkeypatch):
    """text_decision 触发记 ``dec:<id>`` 进账；游标不动时按它去重；时间窗起点＝游标 rev 的入库时刻，查不到退到游标行 updated_at。"""
    rid = L.new_run(ws="qtw", book="qtw", vol="001", pages=[1], from_step="char_decide", level="B", rev_from=1, rev_to=2,
                    event_ids=["dec:a", "e5"], conn=conn)
    L.new_run(ws="qtw", book="qtw", vol="002", pages=[1], from_step="char_decide", level="B", rev_from=1, rev_to=2,
              event_ids=["e6"], conn=conn)
    assert L.decision_ids_seen("qtw", conn=conn) == frozenset({"dec:a"})
    assert L.decision_ids_seen("other", conn=conn) == frozenset()
    assert L.decision_ids_seen("qtw", since="2999-01-01T00:00:00Z", conn=conn) == frozenset()   # 窗外的老单不看
    assert rid
    monkeypatch.setattr(triggers, "rev_times", lambda c, ws, revs: {5: "2026-12-02T12:00:00.000Z"})
    assert loop._decision_since(None, "qtw", 5) == "2026-12-02T12:00:00.000Z"
    L.cursor_set("qtw", 9, conn=conn)
    assert loop._decision_since(None, "qtw", 9) == L.cursor_updated_at("qtw", conn=conn)
