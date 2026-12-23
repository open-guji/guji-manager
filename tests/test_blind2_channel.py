"""两路盲看通道（basis=blind2，GM3 12-23 乙类）：四样齐才放——两路读字＝写入字、答案文件＋封存 sha256、对照全对、批名在点名名单。"""
from types import SimpleNamespace as NS

import pytest

from guji_manager import ai_hold, jiazhu_batch_list
from guji_manager.collect import release_gate
from guji_manager.release_write_guard import blind2_problem as f, check_event

SHA = "30ea7d3d" + "0" * 48 + "6b2f251c"
CTX = {"L": "文宗廟佋穆父", "R": "佋南面子爲穆"}
BATCH = "kx-wei-04b-1223"
BASE = {"level": "ai", "v": "confirm", "basis": "blind2", "shape": "爲", "blind_a": "爲", "blind_b": "爲",
        "answer_file": "答案封存-v2.1/逐格结果-v2.1.tsv", "answer_sha256": SHA, "control_ok": True, "batch": BATCH, "ctx": CTX}


@pytest.fixture(autouse=True)
def listed(monkeypatch, tmp_path):
    lst = tmp_path / "批.txt"
    lst.write_text(f"# x\n{BATCH}\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_JB", lst)
    monkeypatch.setattr(jiazhu_batch_list, "LIST_FILE", lst)      # check_event／release_gate 走叶子模块读名单


def ev(**kw):
    p = {**BASE, **kw}
    return NS(payload=p, target=NS(key="04:93:5:21b", book="04", anchor={}))


def test_pass_when_complete():
    assert f(BASE) is None
    assert check_event(ev(), norm={}) is None
    assert ai_hold.jiazhu_batch_cell_ok("爲", BASE)[0] is True
    assert ai_hold.jiazhu_batch_cell_ok("爲", BASE, batch=BATCH + "~2")[0] is True        # 分片后缀不计


@pytest.mark.parametrize("k", ["blind_a", "blind_b", "answer_file", "answer_sha256", "control_ok", "batch"])
def test_blocked_when_any_item_missing(k):
    p = {x: v for x, v in BASE.items() if x != k}
    assert f(p)
    assert check_event(ev(**{k: None}), norm={})
    assert ai_hold.jiazhu_batch_cell_ok("爲", p)[0] is False


def test_two_paths_differ_or_not_the_written_char():
    assert "不一致" in f({**BASE, "blind_b": "為"})
    assert f({**BASE, "blind_a": "為"})
    assert f({**BASE, "blind_a": "為", "blind_b": "為"})                 # 两路一致但与写入字不同
    assert check_event(ev(blind_b="為"), norm={})
    assert ai_hold.jiazhu_batch_cell_ok("爲", {**BASE, "blind_b": "為"})[0] is False


def test_control_not_all_correct():
    assert f({**BASE, "control_ok": False})
    assert f({**BASE, "control_ok": "yes"})                               # 必须是布尔 True，不是真值
    assert f({**BASE, "control_ok": 1})
    assert check_event(ev(control_ok=False), norm={})


def test_bad_sha_and_unclear():
    assert f({**BASE, "answer_sha256": "30ea7d3d"})                       # 截断的不算封存
    assert f({**BASE, "answer_sha256": SHA.upper()})
    assert f({**BASE, "answer_file": "  "})
    assert f({**BASE, "unclear": True})


def test_batch_not_in_list(monkeypatch, tmp_path):
    assert f({**BASE, "batch": "kx-other-1223"})
    assert check_event(ev(batch="kx-other-1223"), norm={})
    assert ai_hold.jiazhu_batch_cell_ok("爲", BASE, batch="kx-other-1223")[0] is False   # 调用方批名与载荷不一致
    empty = tmp_path / "空.txt"
    empty.write_text("# 没有批\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_JB", empty)
    monkeypatch.setattr(jiazhu_batch_list, "LIST_FILE", empty)
    assert "名单" in f(BASE)
    assert check_event(ev(), norm={})


def test_existing_gates_still_apply():
    assert check_event(ev(ctx={"L": "", "R": ""}), norm={})                                # 上下文 ≥ MIN_CTX
    assert check_event(ev(ctx={"L": "武", "R": "商"}), norm={})
    assert check_event(ev(hold_flag="variant_tie"), norm={})
    assert check_event(ev(pending_reason="diff_hold"), norm={})
    assert check_event(ev(), norm={}, u_of=lambda k: 7) is None                            # 事件没带 u：不核
    assert check_event(ev(u=9), norm={}, u_of=lambda k: 7)                                 # u 串格
    assert ai_hold.jiazhu_batch_cell_ok("爲", {**BASE, "ctx": {"L": "", "R": ""}})[0] is False
    assert ai_hold.jiazhu_batch_cell_ok("爲", {**BASE, "hold_flag": "variant_tie"})[0] is False


def test_other_basis_unchanged_and_human_untouched():
    assert check_event(NS(payload={**BASE, "level": "human"}, target=NS(key="k", book="04", anchor={})), norm={}) is None
    # 没有 basis=blind2 的事件仍走原来的闸（没有第二证据照旧拦）
    p = {"ctx": CTX, "machine": "丙", "ref": "乙"}
    assert ai_hold.jiazhu_batch_cell_ok("甲", p)[0] is False


def test_release_gate_blind2():
    assert release_gate("爲", "為", "為", dict(BASE), {}) is None
    assert release_gate("爲", "為", "為", {**BASE, "control_ok": False}, {})
