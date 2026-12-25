"""A/B、rerun 两臂收尾前补入字格身份账（只写本机、跑完还原），与 decide bench 缺省带 strict_uid、promote 认 uid_gap_pages（GM2 12-03）。"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from guji_manager.jobs import runner as R

STEPS = ["border_detect", "column_geometry", "row_segment", "cell_shrink", "char_ocr", "char_decide", "decide_gate"]
STAGES = {"layout": ["border_detect"], "cut": ["column_geometry", "row_segment", "cell_shrink"],
          "read": ["char_ocr"], "decide": ["char_decide", "decide_gate"]}


@pytest.mark.parametrize("frm,to,want", [
    (None, None, ("char_ocr", True)),
    ("row_segment", None, ("char_ocr", True)),
    ("cut", "decide", ("char_ocr", True)),          # 大步名
    ("char_decide", None, (None, False)),            # 从收尾起：先入账再一次跑
    ("decide", None, (None, False)),
    (None, "char_ocr", None),                         # 不到收尾
    ("decide_gate", None, None),                      # 收尾之后才起
    ("nope", None, None),                             # 认不出：照旧
])
def test_uid_split_plan(frm, to, want):
    assert R.uid_split_plan(STEPS, STAGES, frm, to) == want


def test_uid_split_plan_no_decide():
    assert R.uid_split_plan(["a", "b"], {}, None, None) is None


def _job(tmp_path, plan, fail_first=False):
    j = object.__new__(R.Job)
    j.id, j.aid, j.ws, j.dry = 7, 1, str(tmp_path), False
    j.prep_override = {}
    j.spec = {"pipeline": "guji_default", "book": "03", "pages": "all", "steps": {"from": "row_segment", "to": None},
              "force": False}
    j.calls, j.events = [], []
    led = tmp_path / "uid" / "03.jsonl"
    led.parent.mkdir(parents=True)
    led.write_text("orig\n")
    j._migrate_decide_name = lambda: None
    j._central_events_rows = lambda: 0          # 中心库这工作区没有事件（不走网络）
    j._uid_split = lambda frm, to: (*plan, led) if plan else None
    j.db = lambda *a, **k: None
    j.ev = lambda msg, **k: j.events.append(msg)

    def guji(*args, **kw):
        j.calls.append(args)
        if args[0] == "uid":
            led.write_text("orig\nadvanced\n")
            return "入账 3 页"
        if fail_first and "--to" in args:
            return "== row_segment：5 页\n⚠ 2 页失败\n"
        return "== char_decide：5 页\n"
    j.guji = guji
    j._check_pipeline_out = lambda out: j.calls.append(("check", out))
    return j, led


def test_run_pipeline_split_advances_then_restores(tmp_path):
    j, led = _job(tmp_path, ("char_ocr", True))
    j.run_pipeline()
    heads = [(c[0], c[c.index("--from") + 1] if "--from" in c else None, c[c.index("--to") + 1] if "--to" in c else None)
             for c in j.calls if c[0] == "pipeline"]
    assert heads == [("pipeline", "row_segment", "char_ocr"), ("pipeline", "char_decide", None)]
    order = [c[0] for c in j.calls]
    assert order == ["pipeline", "uid", "pipeline", "check"]
    assert led.read_text() == "orig\n"            # 跑完原样放回：本机账不留本单的入账


def test_run_pipeline_from_decide_single_run(tmp_path):
    j, led = _job(tmp_path, (None, False))
    j.run_pipeline()
    assert [c[0] for c in j.calls] == ["uid", "pipeline", "check"]
    assert led.read_text() == "orig\n"


def test_run_pipeline_first_half_failed_skips(tmp_path):
    j, led = _job(tmp_path, ("char_ocr", True), fail_first=True)
    j.run_pipeline()
    assert [c[0] for c in j.calls] == ["pipeline", "check"]     # 前半段有失败页：不入账、不跑收尾，交给失败判定
    assert "⚠ 2 页失败" in j.calls[-1][1]


def test_run_pipeline_no_ledger_removes_new_file(tmp_path):
    j, led = _job(tmp_path, ("char_ocr", True))
    led.unlink()
    j.run_pipeline()
    assert not led.exists()


def test_run_pipeline_no_plan_unchanged(tmp_path):
    j, led = _job(tmp_path, None)
    j.run_pipeline()
    assert [c[0] for c in j.calls] == ["pipeline", "check"]


# ---- bench：decide 三项缺省带 strict_uid ----

def test_strict_uid_default(monkeypatch):
    from guji_manager.bench import cli as C
    monkeypatch.setattr(C, "cv_has_strict_uid", lambda: True)
    a = {}
    C.strict_uid_default(SimpleNamespace(id="decide"), a)
    assert a == {}                              # 这版缺省关（CV0 12-03），显式开才带
    a = {"strict_uid": "1"}
    C.strict_uid_default(SimpleNamespace(id="decide"), a)
    assert a == {"strict_uid": "1"}
    monkeypatch.setattr(C, "STRICT_UID_DEFAULT", True)
    a = {}
    C.strict_uid_default(SimpleNamespace(id="decide-gate"), a)
    assert a == {"strict_uid": "1"}
    a = {}
    C.strict_uid_default(SimpleNamespace(id="cut-2d"), a)
    assert a == {}
    a = {"strict_uid": "0"}                     # 显式关：摘掉（cv 只看真假，"0" 也算真）
    C.strict_uid_default(SimpleNamespace(id="decide"), a)
    assert a == {}
    monkeypatch.setattr(C, "cv_has_strict_uid", lambda: False)
    a = {}
    C.strict_uid_default(SimpleNamespace(id="decide"), a)   # 旧 cv 不认：不带
    assert a == {}


# ---- promote：uid_gap_pages>0 不论 strict 一律拒升 ----

def test_untrusted_reason_uid_gap():
    from guji_manager.bench import baseline as BL
    ok = {"status": "ok", "metrics": {"human_leak": 0, "uid_gap_pages": 0}}
    assert BL.untrusted_reason(ok) is None
    gap = {"status": "ok", "metrics": {"human_leak": 0, "uid_gap_pages": 3, "uid_gap_strict": False}}
    why = BL.untrusted_reason(gap)
    assert why and "3 页" in why and "guji uid advance" in why
    leak = {"status": "ok", "metrics": {"human_leak": 2}}
    assert "human_leak=2" in BL.untrusted_reason(leak)
    assert BL.untrusted_reason({"trust": {"ok": False, "why": ["人裁泄漏 2 格"]}, "metrics": {"human_leak": 2}}) == "人裁泄漏 2 格"


def test_promote_stmts_refuses_uid_gap():
    from guji_manager.bench import publish as P
    d = {"status": "ok", "bench": "decide", "book": "x", "metrics": {"uid_gap_pages": 1}, "env": {}}
    with pytest.raises(ValueError, match="uid_gap_pages"):
        P._promote_stmts(d, "0.10.29", 1, None)


def test_guard_bad_reports_uid_gap():
    from guji_manager.bench import cli as C
    d = {"status": "ok", "metrics": {"uid_gap_pages": 2, "uid_gap_strict": False}, "guards": []}
    assert any("身份账缺口 2 页" in w for w in C._guard_bad(d, True))


def test_bench_uid_advance_env():
    from guji_manager.bench import cli as C
    a = SimpleNamespace(ws=None)
    assert C.bench_uid_advance_env(SimpleNamespace(id="decide-groups"), a) == {"GUJI_BENCH_UID_ADVANCE": "1"}
    assert C.bench_uid_advance_env(SimpleNamespace(id="cut-2d"), a) == {}
    assert C.bench_uid_advance_env(SimpleNamespace(id="decide"), SimpleNamespace(ws="/my/ws")) == {}   # 本机常用副本是真账：不补


def test_untrusted_reason_uid_gone_ruled():
    from guji_manager.bench import baseline as BL
    assert BL.untrusted_reason({"metrics": {"uid_gone_ruled": 0, "uid_gone_cells": 80}}) is None
    assert "uid_gone_ruled" in BL.untrusted_reason({"metrics": {"uid_gone_ruled": 2}})


def test_uid_ledger_stash_restores_after_killed_job(tmp_path, monkeypatch):
    """单内临时改字格身份账：被杀没还原，下一单开头先用暂存放回原账（2026-12-22 三国志册 16）。"""
    monkeypatch.setattr(R, "HOME", tmp_path / "jobs")
    ledger = tmp_path / "data" / "feedback" / "uid" / "16.jsonl"
    ledger.parent.mkdir(parents=True)
    ledger.write_bytes(b"orig\n")
    b = R.uid_ledger_stash(ledger)
    assert b == b"orig\n"
    ledger.write_bytes(b"orig\ntemp\n")                      # 临时改动，然后进程被杀（没调 put_back）
    assert R.uid_ledger_stash(ledger) == b"orig\n"            # 下一单：先放回原账再暂存
    assert ledger.read_bytes() == b"orig\n"
    ledger.write_bytes(b"orig\ntemp2\n")
    R.uid_ledger_put_back(ledger, b"orig\n")                   # 正常收尾
    assert ledger.read_bytes() == b"orig\n"
    assert not R.uid_ledger_restore_stale(ledger)              # 没有残留暂存


def test_uid_ledger_stash_absent_ledger_removed_after_kill(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path / "jobs")
    ledger = tmp_path / "d" / "uid" / "x.jsonl"
    assert R.uid_ledger_stash(ledger) is None
    ledger.parent.mkdir(parents=True)
    ledger.write_bytes(b"temp\n")
    assert R.uid_ledger_stash(ledger) is None                  # 原本没有账：被杀后残留的临时账删掉
    assert not ledger.exists()
    R.uid_ledger_put_back(ledger, None)
