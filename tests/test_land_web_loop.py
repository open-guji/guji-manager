from guji_manager import waive as _waive
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import land_web_loop as L  # noqa: E402
import pytest



def test_skip_vols_parse():
    assert L.skip_vols("995ejelvk0:060;96mid1ogzk:38,28") == {"995ejelvk0": ["060"], "96mid1ogzk": ["38", "28"]}
    assert L.skip_vols("") == {}


def test_gate_locks(monkeypatch):
    """只剩写库锁（固定分钟窗口 12-28 已删）：殿本、全唐文看锁文件，别的书不设闸。"""
    t = dt.datetime(2026, 12, 5, 20, 47, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": ("状态：锁定", ""))
    assert L.gate("96mid1ogzk", t) and L.gate("995ejelvk0", t.replace(minute=50))      # 持锁：跳过
    assert L.gate("988g3f0wsu", t) == ""                 # 史記没有锁文件，不设闸
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": ("状态：已解锁", ""))
    assert L.gate("96mid1ogzk", t.replace(minute=30)) == ""
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": (None, "x"))
    assert L.gate("96mid1ogzk", t.replace(minute=30))


def test_gate_qtw_lock(monkeypatch):
    t = dt.datetime(2026, 12, 6, 3, 20, tzinfo=dt.timezone.utc)
    seen = []
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": (seen.append(book), ("状态：锁定", ""))[1])
    assert L.gate("995ejelvk0", t)
    assert seen == ["995ejelvk0"]


def test_unchanged_skips_only_same_seq_within_full_interval():
    now = dt.datetime(2026, 12, 6, 7, 0, tzinfo=dt.timezone.utc)
    st = {"b": {"seq": 10, "full": (now - dt.timedelta(hours=1)).isoformat()}}
    assert L.unchanged("b", 10, st, now, 6)                    # 票号没变、1 小时前整跑过：跳
    assert L.unchanged("b", 11, st, now, 6) == ""              # 有新票：跑
    assert L.unchanged("b", 10, st, now, 0.5) == ""            # 到整跑间隔：跑
    assert L.unchanged("new", 3, st, now, 6) == ""             # 新书：跑
    assert L.unchanged("b", 10, {"b": {"seq": 10, "full": "坏"}}, now, 6) == ""


def test_main_reads_cursor_once_and_records_only_ok(monkeypatch, tmp_path):
    sp = tmp_path / "st.json"
    monkeypatch.setenv("LAND_WEB_STATE", str(sp))
    monkeypatch.setattr(L.archived, "load", lambda *a: {})
    calls = {"cur": 0, "one": []}

    def cur():
        calls["cur"] += 1
        return {"a": 5, "b": 7, "c": 9}

    monkeypatch.setattr(L, "cursors", cur)
    monkeypatch.setattr(L, "gate", lambda b, now=None: "锁" if b == "c" else "")
    monkeypatch.setattr(L, "one", lambda b, s, t, x=None: (calls["one"].append(b), {"book": b, "rc": 0 if b == "a" else 1})[1])
    monkeypatch.setattr(L, "sweep_after", lambda b, r, t=900: None)
    assert L.main(["--once"]) == 0
    assert calls["cur"] == 1 and calls["one"] == ["a", "b"]
    import json as _j
    st = _j.loads(sp.read_text(encoding="utf-8"))
    assert set(st) == {"a"} and st["a"]["seq"] == 5             # 失败的 b、闸挡的 c 不记
    calls["one"].clear()
    assert L.main(["--once"]) == 0
    assert calls["one"] == ["b"]                                 # a 票号没变整本跳过
    calls["one"].clear()
    assert L.main(["--once", "--books", "a"]) == 0
    assert calls["one"] == ["a"]                                 # 手动点名照跑


def test_one_passes_allow_1x(monkeypatch):
    seen = {}

    class P:
        returncode, stdout, stderr = 0, '{"fast": 1, "book_text": {"01": {"status": "merged", "pr": "u/pull/9"}}}', ""

    monkeypatch.setattr(L.subprocess, "run", lambda cmd, **k: (seen.setdefault("cmd", cmd), P())[1])
    r = L.one("96mid1ogzk", [], 10, ["01", "05"])
    assert seen["cmd"][-4:] == ["--allow-1x", "01", "05", "--merge-1x"]
    assert r["prs"] == {"01": "u/pull/9"} and r["text"] == {"01": "merged"}
    seen.clear()
    L.one("988g3f0wsu", [], 10, None)
    assert "--allow-1x" not in seen["cmd"]


def test_settle_after_only_when_events(monkeypatch):
    monkeypatch.delenv("LAND_WEB_SETTLE", raising=False)
    called = []
    monkeypatch.setattr(L.settle_step, "settle_one", lambda d: (_ for _ in ()).throw(AssertionError("缺省不该对账")))
    assert L.settle_after("b", {"rc": 0, "events": 3}) is None            # 缺省关
    monkeypatch.setenv("LAND_WEB_SETTLE", "1")
    monkeypatch.setattr(L.settle_step, "settle_one", lambda d: (called.append(d), ("ok", "标 resolved 2 条"))[1])
    assert L.settle_after("b", {"rc": 0, "events": 0}) is None            # 没写新事件：不对账（省读量）
    assert L.settle_after("b", {"rc": 1, "events": 3}) is None            # 落票失败：不对账
    monkeypatch.setenv("LAND_WEB_SETTLE", "0")
    assert L.settle_after("b", {"rc": 0, "events": 3}) is None            # 开关关
    assert not called


def test_settle_after_regates(monkeypatch):
    monkeypatch.setenv("LAND_WEB_SETTLE", "1")
    monkeypatch.setattr(L, "gate", lambda b, now=None: "写库锁：锁定")
    monkeypatch.setattr(L.settle_step, "settle_one", lambda d: (_ for _ in ()).throw(AssertionError("不该跑")))
    r = L.settle_after("96mid1ogzk", {"rc": 0, "events": 2})
    assert r["status"] == "skip" and "写库锁" in r["msg"]


def test_sweep_after_only_after_ok_round_and_never_raises(monkeypatch):
    import subprocess
    from types import SimpleNamespace
    ran = []

    def fake(cmd, **kw):
        ran.append(cmd)
        return SimpleNamespace(returncode=0, stdout='{"marked": {"no-text": 2}, "waiting": {}}', stderr="")
    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.delenv("LAND_WEB_SWEEP", raising=False)
    assert L.sweep_after("b1", {"rc": 1}) is None and not ran                      # 这轮没跑通：不补标
    assert L.sweep_after("b1", {"rc": 0}) == {"status": "ok", "marked": {"no-text": 2}, "waiting": {}}
    assert ran[0][:4] == ["guji", "decision", "consumed-sweep", "b1"] and "--apply" in ran[0]
    monkeypatch.setenv("LAND_WEB_SWEEP", "0")
    assert L.sweep_after("b1", {"rc": 0}) is None                                  # 开关
    monkeypatch.delenv("LAND_WEB_SWEEP")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=2, stdout="", stderr="炸了"))
    assert L.sweep_after("b1", {"rc": 0})["status"] == "fail"


def test_sweep_due_throttle():
    import datetime as dt
    L = __import__("land_web_loop")
    now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
    assert L.sweep_due(None, now, 6)                                   # 没做过 → 到期
    assert not L.sweep_due((now - dt.timedelta(hours=1)).isoformat(), now, 6)
    assert L.sweep_due((now - dt.timedelta(hours=7)).isoformat(), now, 6)
    assert L.sweep_due((now - dt.timedelta(minutes=1)).isoformat(), now, 0)   # 0＝每轮都做（旧行为）
    assert L.sweep_due("坏时间", now, 6)


def test_unchanged_wakes_when_pair_hold_due():
    """整簇票缓落到点了：票号没变也要再跑一轮（缓着的票不能因游标没前进被跳过）；没到点照旧跳过。"""
    now = dt.datetime(2026, 12, 24, 12, 0, tzinfo=dt.timezone.utc)
    st = {"b": {"seq": 5, "full": "2026-12-24T11:30:00+00:00", "skips": [], "hold_due": "2026-12-24T11:59:00Z"}}
    assert L.unchanged("b", 5, st, now, 6) == ""
    st["b"]["hold_due"] = "2026-12-24T12:30:00Z"
    assert L.unchanged("b", 5, st, now, 6) != ""


def test_needs_retry_not_recorded_as_full_run():
    """分支／PR 挡着或书文没推成的一轮不算整跑（12-25 殿本 01/02）：下轮照跑，不等 6 小时。"""
    assert L.needs_retry({"slow": {"swap/01-1x 分支有未合提交（本轮跳过）": 49}})
    assert L.needs_retry({"slow": {"上个 1.x PR 未合": 3}})
    assert L.needs_retry({"slow": {}, "book_text": {"01": {"status": "pr-needed"}}})
    assert L.needs_retry({"slow": {}, "book_text": {"01": {"status": "push-fail"}}})
    assert not L.needs_retry({"slow": {"停落名单（页／u）": 15, "票没带 u": 9}, "book_text": {"01": {"status": "pushed"}}})
    assert not L.needs_retry({})


def test_unchanged_reruns_when_stop_rows_removed():
    """撤停（名单行变少）后，票号没变也整跑；只增行或名单读不出不触发（12-25）。"""
    now = dt.datetime(2026, 12, 25, 8, 0, tzinfo=dt.timezone.utc)
    st = {"b": {"seq": 7, "full": (now - dt.timedelta(hours=1)).isoformat(), "skips": [], "stop": ["页|1|3", "u|1|9"]}}
    assert L.unchanged("b", 7, st, now, 6, [], ["页|1|3", "u|1|9"])        # 名单没变：照旧跳过
    assert L.unchanged("b", 7, st, now, 6, [], ["页|1|3", "u|1|9", "页|2|1"])   # 只增行：不触发
    assert L.unchanged("b", 7, st, now, 6, [], None)                       # 读不出：不触发
    assert L.unchanged("b", 7, st, now, 6, [], ["页|1|3"]) == ""            # 撤了 u|1|9：整跑
    assert L.unchanged("b", 7, {"b": {**st["b"], "stop": None}}, now, 6, [], []) != ""   # 旧状态没存名单：不触发（下次整跑后开始记）


def test_split_test_books_skips_only_listed_ids(monkeypatch):
    """明列的测试书 id 跳过并记一行；别的不合规 id（如册名）照旧交给 land-web 报错（GM2 12-25）。"""
    monkeypatch.delenv("LAND_WEB_TEST_BOOKS", raising=False)
    real, skipped = L.split_test_books(["988g3f0wsu", "zzaudit01", "vol05"])
    assert real == ["988g3f0wsu", "vol05"] and skipped == ["zzaudit01"]
    monkeypatch.setenv("LAND_WEB_TEST_BOOKS", "zzaudit02, zzx")
    real, skipped = L.split_test_books(["zzaudit02", "988g3f0wsu"])
    assert real == ["988g3f0wsu"] and skipped == ["zzaudit02"]


def test_ctx_model_startup_default_warns_required_refuses(monkeypatch):
    from guji_manager import cand_gate
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    monkeypatch.setattr(cand_gate, "_ctx_model", lambda: None)
    monkeypatch.delenv("GUJI_CTX_MODEL_REQUIRED", raising=False)
    assert "没有模型模块" in L.ctx_model_startup_problem()
    monkeypatch.setenv("GUJI_CTX_MODEL_REQUIRED", "1")
    assert L.main(["--once"]) == 3                      # 要求开着：缺了报红退出，不跑落字
    _waive.test_off(monkeypatch, "GUJI_CTX_MODEL_GATE")      # 闸关着不查
    assert L.ctx_model_startup_problem() is None
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    monkeypatch.setattr(cand_gate, "_ctx_model", lambda: (object(), set()))
    assert L.ctx_model_startup_problem() is None


def test_ctx_model_startup_default_does_not_stop_main(monkeypatch):
    """缺省（没设 REQUIRED）缺模型只告警，main 不因此退出码 3。"""
    from guji_manager import cand_gate
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    monkeypatch.delenv("GUJI_CTX_MODEL_REQUIRED", raising=False)
    monkeypatch.setattr(cand_gate, "_ctx_model", lambda: None)
    monkeypatch.setattr(L, "cursors", lambda: {})
    assert L.main(["--once"]) != 3


def test_stuck_alert_after_six_rounds_and_reset():
    """被本轮跳过类原因连续挡 6 轮起每轮报警（书、原因、票数）；一轮不挡就清零（12-26 殿本 01 被分支挡 85 轮没人看见）。"""
    st: dict = {}
    r = {"retry": ["swap/01-1x 分支有未合提交（本轮跳过）"], "retry_votes": {"swap/01-1x 分支有未合提交（本轮跳过）": 12}}
    out = []
    for _ in range(5):
        out += L.stuck_alert(st, "96mid1ogzk", r)
    assert out == []
    al = L.stuck_alert(st, "96mid1ogzk", r)
    assert len(al) == 1 and "96mid1ogzk" in al[0] and "6 轮" in al[0] and "12 张票" in al[0]
    assert L.stuck_alert(st, "96mid1ogzk", {}) == [] and "96mid1ogzk" not in st.get("_stuck", {})
    assert L.stuck_alert(st, "96mid1ogzk", r) == []
