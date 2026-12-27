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
    assert RC.load_table(b"raise SystemExit(1)") is None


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
    assert R._CONFIG_ERR.search("pydantic_core._pydantic_core.ValidationError: 1 validation error")
