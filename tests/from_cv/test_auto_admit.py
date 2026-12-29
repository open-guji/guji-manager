"""`guji db sync` 顺带落库（`feedback/auto_admit.py`）：只跑字形库两个消费者、逐条记账、报错的留着、落了再推。"""

from __future__ import annotations

from contextlib import nullcontext

from guji_manager import cli_db
from guji_manager import waive as _waive
from guji_manager.datastore import workcopy
from guji_manager.feedback.auto_admit import admit_pending, touched
from guji_manager.feedback.consumers import ConsumeResult
from open_guji_cv.feedback.events import EventLog, EventTarget, make_event

ROUTES = """\
- match: {kind: confirm}
  to:
  - {consumer: glyphdb_admit}
  - {consumer: gold_add, shard: char-recognition/confirm}
- match: {kind: glyph_audit}
  to:
  - {consumer: glyph_audit}
"""


def _confirm(seq: int, key: str, ch: str = "甲"):
    return make_event("rev", seq, "confirm", EventTarget(step="glyph_match", unit="char", key=key, book="vol01"),
                      {"shape": ch}, ts=f"2026-10-24T00:00:0{seq}Z")


def _log(tmp_path) -> EventLog:
    fb = tmp_path / "feedback"
    (fb / "events").mkdir(parents=True)
    (fb / "routes.yaml").write_text(ROUTES, encoding="utf-8")
    log = EventLog(fb)
    log.append([_confirm(1, "vol01:1:1:1"), _confirm(2, "vol01:1:1:2"), _confirm(3, "vol01:1:1:3")])
    return log


def _fake(errors_for=()):
    calls = []

    def run(pairs, **kw):
        calls.append([e.id for e, _ in pairs])
        res = ConsumeResult(consumer="glyphdb_admit", n_events=len(pairs), added=len(pairs) - len(errors_for))
        res.errors = [f"{k}: 缓存里没有字块" for k in errors_for]
        return res
    return run, calls


def test_only_glyph_consumers_run_and_failed_events_stay_pending(tmp_path):
    log = _log(tmp_path)
    run, calls = _fake(errors_for=["vol01:1:1:2"])
    out = admit_pending(log, consumers={"glyphdb_admit": run})
    assert calls == [["evt_rev_000001", "evt_rev_000002", "evt_rev_000003"]]
    assert out["glyphdb_admit"]["marked"] == 2 and out["glyphdb_admit"]["left"] == ["evt_rev_000002"]
    assert log.consumed_ids("glyphdb_admit") == {"evt_rev_000001", "evt_rev_000003"}
    assert not log.consumed_ids("gold_add")          # 金标那条去向不归落库管
    assert touched(out)
    # 第二轮只剩那一条
    run2, calls2 = _fake()
    admit_pending(log, consumers={"glyphdb_admit": run2})
    assert calls2 == [["evt_rev_000002"]]


def test_dry_run_counts_only(tmp_path):
    log = _log(tmp_path)
    run, calls = _fake()
    out = admit_pending(log, dry_run=True, consumers={"glyphdb_admit": run})
    assert out == {"glyphdb_admit": {"events": 3, "dry_run": True}} and not calls
    assert not log.consumed_ids("glyphdb_admit") and not touched(out)


def test_nothing_pending_is_untouched(tmp_path):
    log = _log(tmp_path)
    admit_pending(log, consumers={"glyphdb_admit": _fake()[0]})
    out = admit_pending(log, consumers={"glyphdb_admit": _fake()[0]})
    assert out == {} and not touched(out) and not touched({"error": "boom"})


def _wire(tmp_path, monkeypatch, admitted):
    syncs, admits = [], []
    monkeypatch.delenv("GUJI_DATA_BRANCH", raising=False)
    monkeypatch.delenv("GUJI_AUTO_ADMIT", raising=False)
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(cli_db, "_pg_conn", lambda branch=None: nullcontext())
    monkeypatch.setattr(cli_db, "glyph_hooks", lambda ws: None)
    monkeypatch.setattr(workcopy, "sync", lambda *a, **kw: syncs.append(kw["dry_run"]) or {"action": "push"})
    monkeypatch.setattr(cli_db, "_admit_pending", lambda ws, dry: admits.append(dry) or admitted)
    return syncs, admits


def test_sync_pushes_again_after_admitting(tmp_path, monkeypatch):
    syncs, admits = _wire(tmp_path, monkeypatch, {"glyphdb_admit": {"marked": 2, "left": []}})
    res = cli_db.sync_workspace(tmp_path, src=object())
    assert syncs == [False, False] and admits == [False]
    assert res["glyph_admit"]["glyphdb_admit"]["marked"] == 2 and res["after_admit"] == {"action": "push"}


def test_sync_without_new_admissions_pushes_once(tmp_path, monkeypatch):
    syncs, _ = _wire(tmp_path, monkeypatch, {})
    assert "after_admit" not in cli_db.sync_workspace(tmp_path, src=object())
    assert syncs == [False]
    syncs, admits = _wire(tmp_path, monkeypatch, {"glyphdb_admit": {"events": 3, "dry_run": True}})
    cli_db.sync_workspace(tmp_path, src=object(), dry_run=True)
    assert syncs == [True] and admits == [True]


def test_sync_admit_can_be_switched_off(tmp_path, monkeypatch):
    syncs, admits = _wire(tmp_path, monkeypatch, {"glyphdb_admit": {"marked": 1}})
    assert "glyph_admit" not in cli_db.sync_workspace(tmp_path, src=object(), admit=False)
    monkeypatch.setenv("GUJI_AUTO_ADMIT", "0")
    cli_db.sync_workspace(tmp_path, src=object())
    assert syncs == [False, False] and admits == []


def test_stale_evict_of_later_human_instance_is_skipped(tmp_path, monkeypatch):
    """事件早于现行库状态、重放会撤掉后来按人裁回库的例 → 默认跳过不记账（12-09 史記 743 条）。"""
    import cv2
    import numpy as np

    from guji_manager.feedback.auto_admit import split_stale
    from open_guji_cv.clustering.glyph_db import GlyphDB

    img = np.full((80, 80), 255, np.uint8)
    cv2.rectangle(img, (6, 10), (26, 70), 0, 4)
    png = cv2.imencode(".png", img)[1].tobytes()
    g = GlyphDB(tmp_path / "g.db")
    g.require_book_edition = False
    for i, prov in ((1, "human"), (2, "auto")):
        assert g.admit_instance(f"v2:03:94:5:{i}", "應", png, provenance=prov, shape="應",
                                evidence={"event": f"e{i}"}, page="94", col=5, idx=i)
    g.conn.execute("UPDATE admissions SET admitted_at='2026-12-01T00:00:00+00:00'")
    g.conn.commit()
    g.close()

    def ev(seq, iid, ts, **extra):
        return make_event("old", seq, "glyph_audit", EventTarget(step="glyph_audit", unit="cell", key=iid, book="03"),
                          {"v": "evict", "instance_id": iid, **extra}, ts=ts)

    old, new = "2026-11-27T00:00:00Z", "2026-12-05T00:00:00Z"
    pairs = [(e, None) for e in (ev(1, "v2:03:94:5:1", old),                      # 人裁例、事件更早 → 跳过
                                 ev(2, "v2:03:94:5:2", old),                      # 机器例 → 照落
                                 ev(3, "v2:03:94:5:1", new),                      # 事件晚于入库 → 照落
                                 ev(4, "v2:03:94:5:1", old, keep_human=True))]    # keep_human → 照落
    keep, skip = split_stale(pairs, str(tmp_path / "g.db"))
    assert [e.id for e, _ in skip] == ["evt_old_000001"]
    assert len(keep) == 3
    _waive.test_off(monkeypatch, "GUJI_AUTO_ADMIT_STALE_GUARD")
    assert split_stale(pairs, str(tmp_path / "g.db"))[1] == []


def test_gated_skip_is_rechecked_each_run(tmp_path):
    """首次字闸挡下的事件只记跳过账；账版本没变，下一轮仍重判（放行后当轮能入库）。"""
    from guji_manager.feedback.auto_admit import pending_pairs, record_skips
    from guji_manager.feedback.admit_gates import FIRST_TIME
    from guji_manager._cv import RouteTable
    log = _log(tmp_path)
    table = RouteTable.load(log.root / "routes.yaml")
    evs = {e.id: e for e in log.iter_all()}
    ids = list(evs)
    record_skips(log, {ids[0]: evs[ids[0]]}, {ids[0]: f"{FIRST_TIME}（甲）"})
    record_skips(log, {ids[1]: evs[ids[1]]}, {ids[1]: "框重"})            # 普通跳过：账没变就不重试
    got = {e.id for e, _ in pending_pairs(log, table)["glyphdb_admit"]}
    assert ids[0] in got and ids[1] not in got
