"""推库前按事件模型校验（2026-12-01，CV0 要；起因 MJ 6 条 actor=MJ 事件进库、GM4 collect 整轮停）。"""
from __future__ import annotations

import json

import pytest

from tests.test_push_gates import _commit, _git  # noqa: F401  （同一套临时 git 工作区）
from tests.test_push_gates import conn, repo  # noqa: F401


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("GUJI_ALLOW_INVALID_EVENTS", raising=False)


def _ev(seq, actor="user", level=None, kind="confirm", batch="b1", nolevel=False, **extra):
    p = {"v": "confirm", "shape": "曰"}
    if level is None and not nolevel:        # 12-09 起推库要求写 level：缺省按 actor 补
        level = "human" if actor == "user" else "ai"
    if level is not None:
        p.update(level=level, by="claude-x", channel="script")
    return json.dumps({"id": f"evt_{batch}_{seq:06d}", "ts": "2026-12-01T00:00:00Z", "batch": batch, "seq": seq,
                       "actor": actor, "kind": kind, "payload": p,
                       "target": {"step": "seed_admit", "unit": "cell", "key": f"vol03:1:1:{seq}"}, **extra},
                      ensure_ascii=False)


def _files(lines, sub="events", name="b1"):
    return {"W/workspace.yaml": b"id: tws\n", "W/books/vol03.yaml": "id: vol03\n".encode(),
            f"W/feedback/{sub}/{name}.jsonl": "".join(x + "\n" for x in lines).encode()}


def test_check_event_enums():
    from guji_manager.datastore.event_check import check_event
    assert check_event(_ev(1)) is None
    assert check_event(_ev(1, actor="model", level="ai")) is None
    why = check_event(_ev(1, actor="MJ", level="ai"))
    assert why and "actor" in why and "MJ" in why
    assert "level" in check_event(_ev(1, actor="model", level="AI"))
    assert "kind" in check_event(_ev(1, kind="whatever"))
    assert "JSON" in check_event("{坏")
    bad_ch = json.loads(_ev(1, actor="model", level="ai"))
    bad_ch["payload"]["channel"] = "slack"
    assert "channel" in check_event(bad_ch)


@pytest.mark.parametrize("sub", ["events", "rulings", "vision"])
def test_push_refuses_invalid_event_rows(repo, conn, sub):  # noqa: F811
    from guji_manager.datastore.event_check import InvalidEventRefused
    from guji_manager.datastore.importer import import_commit
    c = _commit(repo, _files([_ev(1), _ev(2, actor="MJ", level="ai")], sub=sub), "c1")
    for dry in (True, False):                               # 演练也报
        with pytest.raises(InvalidEventRefused) as ei:
            import_commit(conn, repo, c, dry_run=dry)
        msg = str(ei.value)
        assert "evt_b1_000002" in msg and "actor" in msg and f"feedback/{sub}/b1.jsonl:2" in msg
        assert "evt_b1_000001" not in msg
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0     # 整次不写


def test_existing_bad_rows_not_rechecked_and_escape_hatch(repo, conn, monkeypatch):  # noqa: F811
    """库里已有、这次没动的坏行不查（存量另行处理）；应急放行写进报告。"""
    from guji_manager.datastore.importer import import_commit
    monkeypatch.setenv("GUJI_ALLOW_INVALID_EVENTS", "1")
    rep = import_commit(conn, repo, _commit(repo, _files([_ev(1, actor="MJ", level="ai")]), "c1"))
    assert len(rep.invalid_events) == 1 and "actor" in rep.invalid_events[0]
    monkeypatch.delenv("GUJI_ALLOW_INVALID_EVENTS")
    rep = import_commit(conn, repo, _commit(repo, _files([_ev(1, actor="MJ", level="ai"), _ev(2)]), "c2"))
    assert rep.invalid_events == [] and rep.per_table["events"]["insert"] == 1


def test_non_event_streams_untouched(repo, conn):  # noqa: F811
    """uid 账、钉状态流不是 Event 形状，不按事件模型查。"""
    from guji_manager.datastore.importer import import_commit
    files = _files([_ev(1)])
    files["W/feedback/uid/vol03.jsonl"] = (json.dumps({"id": "u1", "page": 1, "cells": []}) + "\n").encode()
    rep = import_commit(conn, repo, _commit(repo, files, "c1"))
    assert rep.invalid_events == []


# ── 收单遇坏事件跳过（GM4 12-01）：一册混 1 条坏事件，其余正常落 ──

@pytest.fixture
def lenient(monkeypatch, tmp_path):
    from guji_manager._cv import EventLog
    from guji_manager.feedback import lenient_events as LE
    monkeypatch.setattr(EventLog, "read", EventLog.read)          # 测完还原 cv 原版
    if hasattr(EventLog, "_read_file"):
        monkeypatch.setattr(EventLog, "_read_file", EventLog._read_file)
    if hasattr(EventLog, "_decision_events"):
        monkeypatch.setattr(EventLog, "_decision_events", EventLog._decision_events)
    monkeypatch.setattr(LE, "_INSTALLED", False)
    rp = tmp_path / "runs" / "x.skipped_events.jsonl"
    monkeypatch.setenv(LE.SKIP_ENV, "1")
    monkeypatch.setenv(LE.REPORT_ENV, str(rp))
    return rp


def _book_events(tmp_path):
    fb = tmp_path / "fb"
    (fb / "events").mkdir(parents=True)
    good = [json.loads(_ev(i, batch="H-web-vol03")) for i in (1, 2)]
    for g in good:
        g["payload"].update(level="human", by="sheldon", channel="web_vote")
    (fb / "events" / "H-web-vol03.jsonl").write_text("".join(json.dumps(g, ensure_ascii=False) + "\n" for g in good),
                                                    encoding="utf-8")
    (fb / "events" / "MJ-ai-1201-look.jsonl").write_text(_ev(3, actor="MJ", level="ai", batch="MJ-ai-1201-look") + "\n",
                                                         encoding="utf-8")
    return fb


def test_collect_skips_bad_event_rest_land(tmp_path, lenient, capsys):
    from guji_manager import collect as C
    from guji_manager._cv import EventLog
    from guji_manager.feedback import lenient_events as LE
    from guji_manager.feedback.web_votes import latest_human
    fb = _book_events(tmp_path)
    with pytest.raises(Exception):                               # 没装：cv 原版整批炸（GM4 现场）
        list(EventLog(fb).iter_all())
    assert LE.install() is True
    evs = list(EventLog(fb).iter_all(raw=True))
    assert sorted(e.id for e in evs) == ["evt_H-web-vol03_000001", "evt_H-web-vol03_000002"]
    assert sorted(latest_human(evs)) == ["vol03:1:1:1", "vol03:1:1:2"]   # 好事件照常算落定
    list(EventLog(fb).iter_all(raw=True))                         # 再读一遍（多个子进程）不重复记
    rows = LE.load_report(lenient)
    assert len(rows) == 1
    r = rows[0]
    assert r["batch"] == "MJ-ai-1201-look" and r["key"] == "vol03:1:1:3" and r["line"] == 1 and "actor" in r["why"]
    assert C.print_skipped_events(str(lenient)) == 1             # 趟末醒目汇总、写 tsv
    out = capsys.readouterr().out
    assert "跳过 1 条" in out and "MJ-ai-1201-look" in out
    tsv = lenient.with_suffix(".tsv").read_text(encoding="utf-8")
    assert tsv.splitlines()[0].startswith("批名\t格号\tu") and "vol03:1:1:3" in tsv


def test_lenient_off_without_env(monkeypatch):
    from guji_manager.feedback import lenient_events as LE
    monkeypatch.setattr(LE, "_INSTALLED", False)
    monkeypatch.delenv(LE.SKIP_ENV, raising=False)
    assert LE.install() is False


def test_model_claiming_human_refused_new_rows_only(repo, conn):  # noqa: F811
    """12-02（CV4 要）：actor=model 配 payload.level=human 拒推（史記 SJ-歸一-1127 2,138 条就是这样进库的）；
    人判照抄写 actor=user 照收；库里已有、这次没动的旧行不查，读取侧（lenient_events）也不拦。"""
    from guji_manager.datastore.event_check import InvalidEventRefused, check_event
    from guji_manager.datastore.importer import import_commit
    why = check_event(_ev(1, actor="model", level="human"))
    assert why and "actor=model" in why and "human" in why
    assert check_event(_ev(1, actor="user", level="human")) is None
    assert check_event(_ev(1, actor="model")) is None                 # 不写 level 的老写法照收（按规则读）
    with pytest.raises(InvalidEventRefused, match="actor=model"):
        import_commit(conn, repo, _commit(repo, _files([_ev(1, actor="model", level="human")]), "m1"))


def test_lenient_read_keeps_model_human_rows(tmp_path, monkeypatch):
    """读取侧不按组合规则拒：库里旧的 actor=model＋level=human 行照常读出来（是否算人裁由 level 规则管）。"""
    from guji_manager._cv import EventLog
    fb = tmp_path / "feedback"
    (fb / "events").mkdir(parents=True)
    (fb / "events" / "SJ-歸一-1127.jsonl").write_text(_ev(1, actor="model", level="human", batch="SJ-歸一-1127") + "\n",
                                                     encoding="utf-8")
    assert [e.id for e in EventLog(fb).iter_all(raw=True)] == ["evt_SJ-歸一-1127_000001"]


def test_missing_level_refused_unless_exempt():
    """12-09（CV0 定）：缺 payload.level 而读口要靠兜底推级别的，拒推；本来没有级别的、覆盖表／人授意批、非裁定类不要求。"""
    from guji_manager.datastore.event_check import check_event
    why = check_event(_ev(1, nolevel=True))
    assert why and "payload.level" in why
    assert check_event(_ev(1, actor="model", nolevel=True))                     # AI 也要写
    assert check_event(_ev(1, nolevel=True, kind="needs_review")) is None        # 非裁定类
    assert check_event(_ev(1, nolevel=True, batch="SJ-settle-1127-x")) is None   # 覆盖表
    from guji_manager.feedback.levels import HUMAN_MODEL_BATCHES
    hb = sorted(HUMAN_MODEL_BATCHES)[0]
    assert check_event(_ev(1, actor="model", nolevel=True, batch=hb)) is None    # 人授意批
    src = json.loads(_ev(1, actor="model", nolevel=True))
    src["payload"]["source"] = "vision"                                          # 模型判断来源：本来无级别
    assert check_event(src) is None
    mach = json.loads(_ev(1, actor="model", level="machine"))
    assert check_event(mach) is None


def test_admit_candidate_verdict_needs_level():
    """12-09（CV0）：有 admit/reject/unclear 裁决的 admit_candidate 是人裁（replay 读），缺 level 拒推；无裁决的仍是 note。"""
    from guji_manager.datastore.event_check import check_event
    d = json.loads(_ev(1, nolevel=True, kind="admit_candidate"))
    d["payload"]["v"] = "admit"
    assert check_event(d) and "payload.level" in check_event(d)
    d["payload"]["level"] = "human"
    assert check_event(d) is None
    d2 = json.loads(_ev(2, nolevel=True, kind="admit_candidate"))
    d2["payload"]["v"] = "note"
    assert check_event(d2) is None


def test_lenient_keeps_cv_read_so_decisions_still_merge(lenient):
    """12-17：整个换掉 EventLog.read 会丢 decisions/（text_decision）的人裁，collect 的 draft 看不见上一趟写的网站票、每趟重写
    （脉經第2册 H-web-2 重复批）。cv 有 _read_file 时只换「读 events 文件」这一层，read 仍是 cv 原版。"""
    from guji_manager._cv import EventLog
    from guji_manager.feedback import lenient_events as LE
    if not hasattr(EventLog, "_read_file"):
        pytest.skip("旧 cv 没有 _read_file")
    orig_read = EventLog.read
    assert LE.install() is True
    assert EventLog.read is orig_read


def _dec_row(i, *, bad=False):
    """一行决定表行（decisions/pending/）：好的带完整信封；bad＝信封 target 只剩 anchor（12-24 殿本 collect 连败的形状）。"""
    from guji_manager._cv import decision_event_to_row
    e = json.loads(_ev(i, batch="H-web-vol03"))
    e["payload"].update(level="human", by="sheldon", channel="web_vote")
    row = decision_event_to_row(e, "ws1")
    if bad:
        # 12-24 殿本的形状是 target 只剩 anchor（cv 0.10.x 读口缺 step／key 抛，新版 cv 会补默认）；这里用任何版本都过不了的 actor="ai"（汉书 12-24 同类）
        row["extra"]["_ev"]["actor"] = "ai"
    return row


def _dec_book(tmp_path, n_bad):
    fb = tmp_path / "fbd"
    pend = fb / "decisions" / "pending"
    pend.mkdir(parents=True)
    rows = [_dec_row(1)] + [_dec_row(10 + k, bad=True) for k in range(n_bad)]
    (pend / "H-web-vol03.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return fb


def test_decision_row_bad_target_skipped_not_whole_book(tmp_path, lenient, capsys, monkeypatch):
    """决定行信封 target 缺 step／key：cv 原版整本抛；lenient 跳过这一条、报进跳过报告、其余照读。"""
    from guji_manager._cv import EventLog
    from guji_manager.feedback import lenient_events as LE
    from guji_manager._cv import feedback_events_mod as fe
    fe._DECISION_CACHE.clear()
    fb = _dec_book(tmp_path, 1)
    with pytest.raises(Exception):
        list(EventLog(fb).iter_all(raw=True))
    fe._DECISION_CACHE.clear()
    assert LE.install() is True
    evs = list(EventLog(fb).iter_all(raw=True))
    assert [e.id for e in evs] == [_dec_row(1)["id"]]
    assert "⚠⚠ 决定行 1 条读不出" in capsys.readouterr().err
    rows = LE.load_report(lenient)
    assert len(rows) == 1 and rows[0]["id"] == "evt_H-web-vol03_000010" and "决定行还原事件失败" in rows[0]["why"]
    list(EventLog(fb).iter_all(raw=True))                          # 缓存命中，不再重复报
    assert len(LE.load_report(lenient)) == 1


def test_many_bad_decision_rows_hold_their_cells_not_whole_book(tmp_path, lenient, monkeypatch):
    """坏行再多也只扣它们指的格，同一本其余照读；跳过报告逐条在（CV0 来信 #236）。"""
    from guji_manager._cv import EventLog
    from guji_manager._cv import feedback_events_mod as fe
    from guji_manager.feedback import lenient_events as LE
    fe._DECISION_CACHE.clear()
    monkeypatch.setattr(LE, "_BAD", {})
    fb = _dec_book(tmp_path, 25)
    assert LE.install() is True
    assert [e.id for e in EventLog(fb).iter_all(raw=True)] == [_dec_row(1)["id"]]
    assert len(LE.load_report(lenient)) == 25
    want = {"1:1:1": ("曰", "票"), "1:1:10": ("曰", "票"), "1:1:34": ("曰", "票"), "1:1:99": ("曰", "票")}
    notes: list = []
    got, held = LE.hold_bad_cells("003", want, {}, notes)
    assert sorted(got) == ["1:1:1", "1:1:99"] and held == {"1:1:10", "1:1:34"} and "扣住不落" in notes[0]


def test_bad_row_holds_by_u_and_only_in_its_volume(monkeypatch):
    from guji_manager.feedback import lenient_events as LE
    ref = LE._bad_ref({"id": "e1", "batch": "B", "target": {"book": "16", "anchor": {"u": 7}}, "payload": {}})
    monkeypatch.setattr(LE, "_BAD", {"e1": ref})
    char = {"pages": [{"columns": [{"cells": [{"a": "2:3:4", "u": 7}, {"a": "2:3:5", "u": 8}]}]}]}
    want = {"2:3:4": ("曰", "票"), "2:3:5": ("曰", "票")}
    assert LE.hold_bad_cells("016", want, char, [])[1] == {"2:3:4"}
    assert LE.hold_bad_cells("017", want, char, [])[1] == set()


def test_bad_row_without_any_address_stops_book(tmp_path, lenient, monkeypatch):
    """指不出是哪一格、扣不住：整本停。"""
    from guji_manager._cv import EventLog
    from guji_manager._cv import feedback_events_mod as fe
    from guji_manager.feedback import lenient_events as LE
    fe._DECISION_CACHE.clear()
    monkeypatch.setattr(LE, "_BAD", {})
    fb = tmp_path / "fbn"
    pend = fb / "decisions" / "pending"
    pend.mkdir(parents=True)
    row = _dec_row(10, bad=True)
    row["extra"]["_ev"]["target"] = {"step": "seed_admit", "unit": "cell"}
    row["extra"].pop("u", None)
    (pend / "H-web-vol03.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert LE.install() is True
    with pytest.raises(RuntimeError, match="指不出是哪一格"):
        list(EventLog(fb).iter_all(raw=True))
