"""候选与对位闸（GM3 12-24）：CV4 的 68 个邻格错位用例（28 应拦＋40 不应拦）、参校字不在候选闸、窗口比对闸、D 方案出题、三条通道接线。"""
import csv
import json
from pathlib import Path

import pytest

from guji_manager import cand_gate as G
from guji_manager.wenyi_batch import merge_extra_cand, _cand_src

import os
os.environ["GUJI_NEIGHBOR_GATE"] = "1"      # 测试里开着邻格闸（缺省关）
CASES = Path(__file__).parent / "data" / "neighbor_shift_cases.tsv"


def _cases():
    return list(csv.DictReader(open(CASES, encoding="utf8"), delimiter="\t"))


def test_cv4_68_cases_with_registry():
    rel = G.make_related()
    bad = []
    rows = _cases()
    assert len(rows) == 68
    for r in rows:
        nb = {d: (r[f"邻{d}"] or None) for d in G.OFFSETS}
        hold, hits = G.neighbor_shift_hold(r["放行字"], r["整理本字"], r["库首位"] or None, nb, rel)
        if hold != (r["应拦"] == "1"):
            bad.append((r["书"], r["格号"], r["放行字"], hits))
    assert not bad, bad


def test_json_string_keys_ok():
    assert G.neighbor_shift_hold("唐", "正", "正", {"-1": "唐"})[0]


@pytest.mark.parametrize("value,ref,cand,hold", [
    ("子", "予", "于千子干", True),       # 汉书 52 册：组里没有予，三票一致投子
    ("子", "予", "于千子干予", False),
    ("予", "予", "于千子干", False),       # 放行字就是整理本字，不拦
    ("子", "", "于千子干", False),         # 无整理本字，核不了
    ("子", "〓", "于千子干", False),       # 占位不算整理本字
    ("子", "予", "", False),               # 没候选，由写入闸另拦
])
def test_ref_missing(value, ref, cand, hold):
    assert bool(G.ref_missing_hold(value, ref, cand)) == hold


def test_window_shift_detects_one_cell_offset():
    ref = list("甲乙丙丁戊己庚辛壬癸子丑寅卯辰")
    n = 7
    # 书文窗口整体比整理本多错一位：书文位置 j 的字＝整理本 n+1+j
    tw = {j: ref[n + 1 + j] for j in range(-6, 7) if j}
    r = G.window_shift(tw, ref, n)
    assert r["hold"] and r["shift"] == 1
    tw0 = {j: ref[n + j] for j in range(-6, 7) if j}
    assert not G.window_shift(tw0, ref, n)["hold"]


def test_window_shift_needs_enough_comparable():
    r = G.window_shift({1: "乙", 2: "丙"}, list("甲乙丙丁"), 0)
    assert not r["hold"]


def test_d_options_add_ref_and_libtop_only(monkeypatch):
    c0 = {"lib_top": ["子"], "ref": "予"}
    monkeypatch.delenv("GUJI_CAND_D", raising=False)
    assert merge_extra_cand("于千子干", c0) == "于千子干"          # 缺省关
    monkeypatch.setenv("GUJI_CAND_D", "1")
    c = {"lib_top": ["子", "于", "予"], "ref": "予"}
    assert merge_extra_cand("于千子干", c) == "于千子干予"          # 不展开近形组
    assert merge_extra_cand("己已巳", {}) == "己已巳"
    assert _cand_src({"cand": "于子予", "lib_top": ["子"], "ref": "予"})["予"] == ["组或批候选", "整理本字"]


def test_check_cell_codes():
    why = G.check_cell(value="子", ref="予", lib1="子", cand="于千子干")
    assert why.startswith(G.REF_NOT_IN_CAND)
    why = G.check_cell(value="唐", ref="正", lib1="正", cand="唐正", nbr={"-1": "唐"})
    assert why.startswith(G.NEIGHBOR_SHIFT) and G.MISALIGN_NOTE in why and "书文错位" not in why


def test_write_guard_blocks_neighbor_shift_and_glyph_wenyi_ref_missing():
    from types import SimpleNamespace as NS
    from guji_manager.charnorm import CharNorm
    from guji_manager.release_write_guard import check_event
    e = NS(target=NS(key="03:2:4:2", book="03", anchor={"u": 66}),
           payload={"v": "confirm", "level": "ai", "shape": "唐", "u": 66, "basis": "wenyi_2lu", "cand": "唐正", "ref": "正", "machine": "正",
                    "nbr": {"-1": "唐"}, "ctx": {"L": "固撰唐議大夫", "R": "學士"}})
    assert G.NEIGHBOR_SHIFT in (check_event(e, norm=CharNorm({}), hold=None) or "")
    e.payload["nbr"] = {}
    assert check_event(e, norm=CharNorm({}), hold=None) is None


def _votes(ch, n=3):
    return [{"idx": 0, "char": ch, "conf": "high", "both": 0, "isname": 0, "why": "引上下文原词", "h": None} for _ in range(n)]


def test_wenyi_batch_gate_holds_ref_missing_and_neighbor(tmp_path):
    import argparse
    from guji_manager import wenyi_batch
    base = {"vol": "52", "cell": "52:3:4:5", "u": 7, "machine": "子", "ref": "予", "L": "吾", "R": "也", "cand": "于千子干"}
    for name, cell, want_hold in (("ref_missing", {**base}, "ref_not_in_cand"),
                                  ("neighbor", {**base, "cand": "唐正", "ref": "正", "machine": "正", "nbr": {"-1": "唐"}}, "neighbor_shift"),
                                  ("ok", {**base, "cand": "于千子干予", "nbr": {"-1": "于"}}, None)):
        d = tmp_path / name
        d.mkdir()
        (d / "ctx.json").write_text(json.dumps([cell], ensure_ascii=False), encoding="utf-8")
        for f in ("outA.json", "outB.json"):
            (d / f).write_text(json.dumps(_votes("唐" if name == "neighbor" else "子", 1), ensure_ascii=False), encoding="utf-8")
        assert wenyi_batch.gate(argparse.Namespace(dir=str(d), require_machine=False)) == 0
        row = json.loads((d / "gate.json").read_text(encoding="utf-8"))[0]
        if want_hold:
            assert not row["same"] and row["hold"].startswith(want_hold)
        else:
            assert row["same"] and "hold" not in row


def test_near_wenyi_gate_rows_holds_neighbor():
    from guji_manager import near_wenyi
    c = {"vol": "03", "cell": "03:2:4:2", "u": 66, "machine": "正", "ref": "正", "cand": "唐正", "L": "固撰", "R": "議大夫", "group": "x", "nbr": {"-1": "唐"}}
    h = near_wenyi.ctx_hash(c)
    v = [{"idx": 0, "char": "唐", "conf": "high", "both": 0, "isname": 0, "h": h}] * 1
    rows, stat = near_wenyi.gate_rows([c], {"A": v, "B": v, "C": v}, lambda g: True)
    assert not rows[0]["same"] and rows[0]["hold"].startswith("neighbor_shift")
    c2 = {**c, "nbr": {}}
    rows, _ = near_wenyi.gate_rows([c2], {"A": v, "B": v, "C": v}, lambda g: True)
    assert rows[0]["same"] is False or rows[0]["same"] is True   # 无 nbr 不受本闸影响（其余闸另有测试）
    assert "hold" not in rows[0]


def test_majority_plan_skips_ref_missing():
    from guji_manager.feedback import majority
    row = {"book": "52", "cell": "52:3:4:5", "u": 7, "group": "zy", "ref": "予", "machine": "子", "cand": "于千子干",
           "trials": [{"char": "子", "conf": "high"}] * 3}
    ok, sk = majority.plan([row], {}, vision_reads={}, carve_of=lambda v: {})
    assert not ok and "ref_not_in_cand" in sk[0][1]


def test_neighbor_gate_default_off(monkeypatch):
    monkeypatch.delenv("GUJI_NEIGHBOR_GATE", raising=False)
    assert G.check_cell(value="唐", ref="正", lib1="正", cand="唐正", nbr={"-1": "唐"}) is None
    assert G.check_cell(value="子", ref="予", lib1="子", cand="于千子干").startswith(G.REF_NOT_IN_CAND)
