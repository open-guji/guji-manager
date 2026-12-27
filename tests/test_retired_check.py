"""退役参数键：交单预检拒交（表按单子钉的 cv 提交读）＋执行机把 RetiredParamError 记 blocked（#32022）。"""
import json

from guji_manager.jobs import retired_check as RC
from guji_manager.jobs import runner as R
from guji_manager.jobs.submit_gate import GateResult

SRC = b'''
from dataclasses import dataclass
@dataclass(frozen=True)
class Retired:
    value: object
    in_dump: str
    step_version: str
    since: str
    why: str
RETIRED = {"cell_shrink.manual_fit_clamp": Retired(False, "never", "1.26", "0.12.46", "x"),
           "row_segment.manual_follow_window": Retired(False, "never", "1.0", "0.12.46", "x")}
'''
TABLE = {"cell_shrink.manual_fit_clamp": (False, "0.12.46"), "row_segment.manual_follow_window": (False, "0.12.46")}


def test_load_table():
    assert RC.load_table(SRC) == TABLE
    assert RC.load_table(None) == {}            # 那版 cv 没有这套机制
    assert RC.load_table(b"def (") is None                  # 语法树、exec 都读不了：只告警


def test_scan_params_only_non_registered_values():
    p = {"cell_shrink": {"manual_fit_clamp": True, "other": 1}, "row_segment": {"manual_follow_window": False}}
    hits = RC.scan_params(p, TABLE, "册 yaml 的 params")
    assert [h["key"] for h in hits] == ["cell_shrink.manual_fit_clamp"]      # 写登记值的 cv 静默丢，不拦


def test_check_layers_overrides_and_switches():
    layers = [("册 yaml", {"params": {"row_segment": {"manual_follow_window": True}}, "page_switches": "ps.jsonl"})]
    sw = "\n".join(json.dumps(x) for x in [
        {"book": "2", "step": "cell_shrink", "pages": [1], "set": {"manual_fit_clamp": True}},
        {"book": "9", "step": "cell_shrink", "pages": [1], "set": {"manual_fit_clamp": True}},   # 别的册
        {"book": "2", "step": "cell_shrink", "pages": [2], "set": {"other": 1}}])
    res = GateResult()
    hits = RC.check(res, table=TABLE, vol="2", ref="v0.12.47", layers=layers, ov={},
                    extra=[("单子 override", {"params": {"cell_shrink": {"manual_fit_clamp": True}}})],
                    ws="w", gws=None, fetch=lambda w, rel: sw)
    assert len(hits) == 3 and len(res.problems) == 3
    assert any("ps.jsonl 第 1 行" in p and "删掉这一行" in p for p in res.problems)


def test_unreadable_table_or_switches_only_warn():
    res = GateResult()
    RC.check(res, table=None, vol="2", ref="v1", layers=[], ov={}, extra=[], ws="w", gws=None)
    assert not res.problems and res.warnings
    res = GateResult()
    RC.check(res, table=TABLE, vol="2", ref="v1", layers=[("册 yaml", {"page_switches": "a.jsonl"})], ov={},
             extra=[], ws="w", gws=None, fetch=lambda w, rel: None)
    assert not res.problems and "取不到" in res.warnings[0]


def test_runner_recognizes_retired_error():
    msg = ("准备「取原图」段失败：bash rerun_prep.sh 2 退出码 1：open_guji_cv.core.retired_params.RetiredParamError: "
           "maijing_page_switches.jsonl 第 1 行：cell_shrink.manual_fit_clamp 从 cv 0.12.46 起已退役，行为固定为 False（开关清理）")
    assert R._CONFIG_ERR.search(msg)                   # 不再算环境失败
    m = R._RETIRED_ERR.search(msg)
    assert m["key"] == "cell_shrink.manual_fit_clamp" and m["where"] == "maijing_page_switches.jsonl 第 1 行" \
        and m["since"] == "0.12.46" and m["fixed"] == "False"
    # 机器上 cv 装错版本也会报 ValidationError，不能一律当配置错（协调者 12-27）
    assert not R._CONFIG_ERR.search("pydantic_core._pydantic_core.ValidationError: 1 validation error")


def test_load_table_ast_without_exec_and_fallback():
    import sys
    before = set(sys.modules)
    assert RC.load_table(SRC) == TABLE                    # 先走语法树，不执行代码
    assert "_guji_retired_params_probe" not in set(sys.modules) - before
    odd = SRC + b'\nRETIRED.update({f"a.{k}": Retired(1, "never", "1", "0.1", "x") for k in "ab"})\n'
    assert RC.load_table(odd) == {**TABLE, "a.a": (1, "0.1"), "a.b": (1, "0.1")}   # 推导式：语法树读不了，退回 exec
    assert RC._table_from_ast(SRC.decode()) == TABLE


def test_why_picks_exception_line_not_summary():
    lines = ["Traceback (most recent call last):", '  File "a.py", line 1, in f', "    boom()",
             "open_guji_cv.core.corpus_pin.CorpusDrift: 语料库 v7 的清单与当前文件不符（改了 2）；先 guji corpus pin",
             "✗ glyph_match 返回码 1，后面的步不跑了", "  ⓘ 本册产物还没存进产物包"]
    w = R._why(lines, 1)
    assert w.startswith("open_guji_cv.core.corpus_pin.CorpusDrift: 语料库 v7") and "glyph_match 返回码 1" in w
    assert R._why(["✗ x 返回码 1"], 1) == "✗ x 返回码 1"           # 没有 traceback：照旧


def _bare_job(monkeypatch):
    j = R.Job.__new__(R.Job)
    j.dry, j.stage, j.events = False, "prep", []
    j.ev = lambda m, level="info", **k: j.events.append((level, m))
    return j


def test_pin_gate_blocks_on_drift_and_only_warns_when_unreadable(monkeypatch):
    from guji_manager.jobs import submit_gate as SG
    j = _bare_job(monkeypatch)
    bad = GateResult(problems=["5：语料总号 7（底库 b43）对不上目标 cv"])
    monkeypatch.setattr(SG, "check", lambda sp, probe=True, only_pins=False: bad)
    import pytest
    with pytest.raises(R.StageError) as e:
        j._pin_gate({"book": "5"})
    assert e.value.outcome == "blocked" and "b43" in str(e.value) and "不会自动重排" in str(e.value)
    monkeypatch.setattr(SG, "check", lambda *a, **k: (_ for _ in ()).throw(OSError("连不上中心库")))
    j._pin_gate({"book": "5"})                                 # 核不成：只告警，照旧往下
    assert j.events and j.events[-1][0] == "warn"
    monkeypatch.setenv("GUJI_PREP_PIN_GATE", "0")
    monkeypatch.setattr(SG, "check", lambda *a, **k: bad)
    j._pin_gate({"book": "5"})                                 # 关了闸


def test_cv_head_ok_only_when_seed_matches(tmp_path, monkeypatch):
    import subprocess
    repo = tmp_path / "seed"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    g("init", "-q"); g("config", "user.email", "a@b"); g("config", "user.name", "x")
    (repo / "f").write_text("1"); g("add", "f"); g("commit", "-qm", "one"); one = g("rev-parse", "HEAD")
    (repo / "f").write_text("2"); g("commit", "-qam", "two")
    monkeypatch.setattr(R, "SEED", repo)
    j = _bare_job(monkeypatch)
    j.dry, j.spec = False, {"cv": one}
    assert not j._cv_head_ok()                  # 种子仓被快进到 two：不能跳过准备
    assert any("不跳过准备" in m for _lv, m in j.events)
    g("checkout", "-q", one)
    assert j._cv_head_ok()                      # 对上了：可以跳
    monkeypatch.setattr(R, "SEED", tmp_path / "none")
    assert not j._cv_head_ok()                  # 读不出 HEAD：当作不一致


def test_update_self_skips_while_a_job_runs(tmp_path, monkeypatch, capsys):
    import os
    from guji_manager.jobs import cli as C
    monkeypatch.setattr(R, "HOME", tmp_path)
    (tmp_path / "run-one-42.pid").write_text(str(os.getpid()))      # 本进程当「还在跑的 run-one」
    assert C._busy_run_ones() == [42]
    monkeypatch.setattr(R, "_runner_outdated", lambda: True)
    monkeypatch.setattr(R, "_manager_outdated", lambda: True)
    monkeypatch.setattr(R, "_refresh_runner", lambda: (_ for _ in ()).throw(AssertionError("不该更新")))
    assert C._update_self() == 0
    assert "#42" in capsys.readouterr().out
    (tmp_path / "run-one-42.pid").write_text("999999")               # 进程已不在：照常更新
    assert C._busy_run_ones() == []
