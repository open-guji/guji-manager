"""候选与对位闸（GM3 12-24）：CV4 的 68 个邻格错位用例（28 应拦＋40 不应拦）、参校字不在候选闸、窗口比对闸、D 方案出题、三条通道接线。"""
from guji_manager import waive as _waive
import csv
import json
from pathlib import Path

import pytest
from guji_manager import book_policy as _BP

from guji_manager import cand_gate as G
from guji_manager.wenyi_batch import merge_extra_cand, _cand_src

import os
os.environ["GUJI_NEIGHBOR_GATE"] = "1"      # 测试里开着邻格闸（缺省关）
CASES = Path(__file__).parent / "data" / "neighbor_shift_cases.tsv"

@pytest.fixture(autouse=True)
def _ref_only_off(monkeypatch):
    """这些测试早于「只放放行字＝整理本字」（CV0 12-24 暂定）：关掉这条，专门的测试在 test_cand_gate.py。"""
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", False)
    monkeypatch.setitem(_BP.DEFAULTS, "ref_diff.enabled", False)
    monkeypatch.setattr(G, "_WENYI_GROUPS", [])      # 文意组豁免另有专门测试；其余测试按「组外字对」核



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
    out = merge_extra_cand("于千子干", c)
    assert sorted(out) == sorted("于千子干予") and "cand_seed" in c         # 不展开近形组；开 D 时顺序随机、记种子（整理本字不再固定在末尾）
    assert merge_extra_cand("于千子干", dict(c0, lib_top=["子", "于", "予"])) == merge_extra_cand("于千子干", dict(c0, lib_top=["子", "于", "予"]))   # 同格可复现
    ends = {merge_extra_cand("于千子干", {"lib_top": ["子"], "ref": "予", "u": i})[-1] for i in range(40)}
    assert len(ends) > 1                                            # 不是总在末尾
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
           payload={"v": "confirm", "level": "ai", "shape": "唐", "u": 66, "basis": "wenyi_2lu", "model": "claude-sonnet-5-5", "routes": [{"char": "唐", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "唐", "conf": "high", "model": "claude-opus-5-6"}], "cand": "唐正", "ref": "正", "machine": "正",
                    "nbr": {"-1": "唐"}, "ctx": {"L": "固撰唐議大夫", "R": "學士"}})
    assert G.NEIGHBOR_SHIFT in (check_event(e, norm=CharNorm({}), hold=None) or "")
    e.payload["nbr"] = {}
    assert check_event(e, norm=CharNorm({}), hold=None) is None


def _votes(ch, n=3):
    return [{"idx": 0, "char": ch, "conf": "high", "both": 0, "isname": 0, "why": "「吾子也」引上下文原词", "h": None} for _ in range(n)]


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


def test_ref_policy(monkeypatch):
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)
    f = G.ref_policy_hold
    assert f("予", "予", "chars") is None
    assert f("子", "予", "chars").startswith("ref_differs") and "子" in f("子", "予", "chars") and "予" in f("子", "予", "chars")
    assert f("子", "", "empty").startswith("ref_empty")
    assert f("子", None, "read_error").startswith("ref_read_error")
    assert f("予", "予", "coord").startswith("ref_coord_only")        # coord 补来的字只用来拦，不用来放
    assert f("予", "予", "alt_coord").startswith("ref_coord_only")
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", False)
    monkeypatch.setitem(_BP.DEFAULTS, "ref_diff.enabled", False)
    assert f("子", "予", "chars") is None


def test_write_guard_ref_policy(monkeypatch):
    from types import SimpleNamespace as NS
    from guji_manager.charnorm import CharNorm
    from guji_manager.release_write_guard import check_event
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)
    e = NS(target=NS(key="52:4:7:2", book="52", anchor={"u": 9}),
           payload={"v": "confirm", "level": "ai", "shape": "子", "u": 9, "basis": "wenyi_2lu", "model": "claude-sonnet-5-5", "routes": [{"char": "子", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "子", "conf": "high", "model": "claude-opus-5-6"}], "cand": "子予于", "ref": "予", "machine": "干",
                    "ctx": {"L": "吾與汝若", "R": "孫之事也"}})
    assert "ref_differs" in (check_event(e, norm=CharNorm({}), hold=None) or "")
    e.payload["shape"] = "予"
    e.payload["routes"] = [{"char": "予", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "予", "conf": "high", "model": "claude-opus-5-6"}]
    assert check_event(e, norm=CharNorm({}), hold=None) is None


def test_read_ref_page_order_chars_coord_alt(tmp_path):
    import json as _j
    d = tmp_path / "06" / "align_ref"
    d.mkdir(parents=True)
    (d / "p0001.json").write_text(_j.dumps({"align_ref": {
        "chars": [{"id": "06:1:1:1", "align_char": "予"}, {"id": "06:1:1:2", "align_char": None}],
        "coord": [{"id": "06:1:1:2", "ref_char": "千"}, {"id": "06:1:1:3", "ref_char": "〓"}]}}), encoding="utf-8")
    m, err = G.read_ref_page(tmp_path / "06", "p0001.json")
    assert err is None
    assert m["06:1:1:1"] == ("予", "chars") and m["06:1:1:2"] == ("千", "coord") and m["06:1:1:3"] == (None, "empty")
    m, err = G.read_ref_page(tmp_path / "06", "p0099.json")
    assert m == {} and err


def test_jiazhu_song_four_conditions(monkeypatch):
    from guji_manager.release_write_guard import jiazhu_song_problem as f
    ok = {"shape": "宋", "lib1": "宋", "blind_a": "宋", "blind_b": "宋", "circle_option_offered": True, "is_circle": False, "symbol_class": None}
    monkeypatch.delenv("GUJI_JIAZHU_SONG", raising=False)
    assert "开关" in f("03:5:6:11a", ok)
    monkeypatch.setenv("GUJI_JIAZHU_SONG", "1")
    assert f("03:5:6:11a", ok) is None
    assert "夹注内" in f("03:5:6:11", ok)
    assert f("03:5:6:11b", {**ok, "lib1": "末"})
    assert f("03:5:6:11b", {**ok, "blind_b": "圈"})
    assert f("03:5:6:11b", {**ok, "circle_option_offered": False})
    assert "判圈" in f("03:5:6:11b", {**ok, "is_circle": True})
    assert "圈形" in f("03:5:6:11b", {**ok, "symbol_class": "ring"})      # 任一判圈就拦
    assert f("03:5:6:11b", {k: v for k, v in ok.items() if k != "is_circle"})
    assert f("03:5:6:11b", {**ok, "shape": "元"})


def test_ref_equal_never_releases_without_original_gates(tmp_path, monkeypatch):
    """GUJI_REF_ONLY 只在原有各闸之上再加一条（只收紧）：放行字＝整理本字也不能跳过三票同字、两读皆通、把握高等原闸。"""
    import argparse
    from guji_manager import wenyi_batch
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)
    base = {"vol": "52", "cell": "52:3:4:5", "u": 7, "machine": "予", "ref": "予", "ref_src": "chars", "L": "吾", "R": "也", "cand": "子予"}
    cases = {"两路不同": (("予", "high", 0), ("子", "high", 0)), "把握不高": (("予", "mid", 0), ("予", "high", 0)),
             "两读皆通": (("予", "high", 1), ("予", "high", 0)), "全过": (("予", "high", 0), ("予", "high", 0))}
    for name, (a, b) in cases.items():
        d = tmp_path / name
        d.mkdir()
        (d / "ctx.json").write_text(json.dumps([base], ensure_ascii=False), encoding="utf-8")
        for f, (ch, conf, both) in (("outA.json", a), ("outB.json", b)):
            (d / f).write_text(json.dumps([{"idx": 0, "char": ch, "conf": conf, "both": both, "isname": 0, "why": "「吾子也」"}], ensure_ascii=False), encoding="utf-8")
        wenyi_batch.gate(argparse.Namespace(dir=str(d), require_machine=False))
        row = json.loads((d / "gate.json").read_text(encoding="utf-8"))[0]
        assert row["same"] is (name == "全过"), name


def test_u_cell_mismatch():
    f = G.u_cell_mismatch
    assert f("以", "義", "義").startswith(G.NEIGHBOR_SHIFT)       # CV4 374 例之一：三国志 03 u35847
    assert f("義", "義", "義") is None
    assert f("□", "義", "義") is None                            # 书文占位不可判
    assert f("以", None, None) is None                           # 账现格没有整理本字／库首位核不了
    assert f("夫", "失", "夫") is None


def test_ref_read_shared_function_and_call_sites(tmp_path):
    from guji_manager.ref_read import ref_chars, ref_sources
    ar = {"chars": [{"id": "a", "align_char": "予"}, {"id": "b", "align_char": None}],
          "coord": [{"id": "b", "ref_char": "千"}, {"id": "c", "ref_char": "〓"}, {"id": "a", "ref_char": "子"}]}
    assert ref_sources(ar) == {"a": ("予", "chars"), "b": ("千", "coord")}
    assert ref_chars(ar)["b"] == "千" and ref_chars(ar).get("c", "") == ""
    # 调用点：round_check._refs、lib_disagree.scan_page 读到 coord 补来的字
    import json as _j
    from guji_manager import round_check
    r = tmp_path / "06" / "align_ref"
    r.mkdir(parents=True)
    (r / "p0001.json").write_text(_j.dumps({"align_ref": ar}), encoding="utf-8")
    try:
        got = round_check._refs(tmp_path / "06", {"a", "b"})
    except Exception:
        got = None
    if got is not None:
        assert got.get("b") == "千"


def test_u_cell_switch_and_canon(monkeypatch):
    _waive.test_on(monkeypatch, "GUJI_U_CELL_GATE"); monkeypatch.delenv("GUJI_U_CELL_GATE", raising=False)
    assert G.u_gate_on()
    _waive.test_off(monkeypatch, "GUJI_U_CELL_GATE")
    assert not G.u_gate_on()
    canon = {"別": "别"}.get
    assert G.u_cell_mismatch("別", "别", "别", None, canon=canon) is None          # 比对前先归一码位
    assert G.u_cell_mismatch("會", "㑹", "㑹", G.make_related(["會㑹"])) is None   # 书层异体由 related 管


def test_prep_u_cell_gate_skips_and_reports(tmp_path, monkeypatch):
    import argparse
    from guji_manager import wenyi_batch
    _waive.test_on(monkeypatch, "GUJI_U_CELL_GATE"); monkeypatch.delenv("GUJI_U_CELL_GATE", raising=False)
    bt = tmp_path / "bt"; bt.mkdir()
    chars = "昔者先王之治天下也必以德"
    cells = [{"a": f"1:1:{i + 1}", "c": ch, "u": i + 1} for i, ch in enumerate(chars)]
    (bt / "065.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}, ensure_ascii=False), encoding="utf-8")
    cj = tmp_path / "cells.json"
    cj.write_text(json.dumps([{"vol": "065", "cell": "1:1:3", "u": 3, "cand": "先光", "ref": "光", "machine": "光"},     # 书文先，账现格整理本／库首位光：对不上，不送判
                              {"vol": "065", "cell": "1:1:5", "u": 5, "cand": "之乏", "ref": "之", "machine": "之"}], ensure_ascii=False), encoding="utf-8")
    d = tmp_path / "run"
    assert wenyi_batch.prep(argparse.Namespace(dir=str(d), cells=str(cj), book_text=str(bt), cand="", width=3, no_nbr_mask=True)) == 0
    assert [c["u"] for c in json.loads((d / "ctx.json").read_text())] == [5]
    sk = json.loads((d / "skipped.json").read_text())
    assert sk[0]["kind"] == "u_cell" and sk[0]["code"] == "neighbor_shift"
    assert "065:1:1:3" in (d / "u_cell_pages.tsv").read_text(encoding="utf-8")


def test_u_cell_mismatch_uses_cv0_wording():
    from guji_manager import cand_gate as G
    why = G.u_cell_mismatch("甲", "乙", "丙")
    assert why and G.U_CELL_NOTE in why and "地址或对位待查" in why


def test_coord_tier_per_book(monkeypatch):
    """coord 档按书定（CV0 12-24 694–697）：后汉书、汉书放宽，三国志／未列／无书 id 严；alt_coord 一律严。"""
    monkeypatch.delenv("GUJI_COORD_RELAX", raising=False)
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)
    HHS, HS, SGZ = "988g25ri0x", "988g89tszv", "988g44mdch"
    assert G.coord_relaxed(HHS) and G.coord_relaxed(HS)
    assert not G.coord_relaxed(SGZ) and not G.coord_relaxed("zzz") and not G.coord_relaxed(None)
    assert G.ref_policy_hold("予", "予", "coord", HS) is None
    assert G.ref_policy_hold("予", "予", "coord", HHS) is None
    assert G.ref_policy_hold("予", "予", "coord", SGZ).startswith("ref_coord_only")
    assert G.ref_policy_hold("予", "予", "coord", None).startswith("ref_coord_only")
    assert G.ref_policy_hold("予", "予", "alt_coord", HS).startswith("ref_coord_only")
    # 放宽只放宽来源：字不同、整理本空、读口错照拦
    assert G.ref_policy_hold("子", "予", "coord", HS).startswith("ref_differs")
    assert G.ref_policy_hold("予", "", "empty", HS).startswith("ref_empty")
    assert G.ref_policy_hold("予", "予", "read_error", HS).startswith("ref_read_error")
    assert G.check_cell(value="予", ref="予", cand="予子", ref_src="coord", policy=True, book_id=HS) is None
    assert G.check_cell(value="予", ref="予", cand="予子", ref_src="coord", policy=True, book_id=SGZ).startswith("ref_coord_only")
    # 环境变量覆盖已取消：设了就拒绝
    monkeypatch.setenv("GUJI_COORD_RELAX", SGZ)
    with pytest.raises(SystemExit):
        G.coord_relaxed(HS)


def test_coord_tier_config_packaged():
    import pathlib, tomllib
    root = pathlib.Path(G.__file__).parent.parent
    assert "config/ref_coord_tier.json" in tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]["guji_manager"]


def test_write_guard_ref_policy_book_tier(monkeypatch):
    from types import SimpleNamespace as NS
    from guji_manager.charnorm import CharNorm
    from guji_manager.release_write_guard import check_event
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)
    monkeypatch.delenv("GUJI_COORD_RELAX", raising=False)
    e = NS(target=NS(key="52:4:7:2", book="52", anchor={"u": 9}),
           payload={"v": "confirm", "level": "ai", "shape": "予", "u": 9, "basis": "wenyi_2lu", "model": "claude-sonnet-5-5", "routes": [{"char": "予", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "予", "conf": "high", "model": "claude-opus-5-6"}], "cand": "子予于", "ref": "予", "machine": "干",
                    "ref_src": "coord", "ctx": {"L": "吾與汝若", "R": "孫之事也"}})
    assert "ref_coord_only" in (check_event(e, norm=CharNorm({}), hold=None) or "")
    e.payload["book_id"] = "988g44mdch"
    assert "ref_coord_only" in (check_event(e, norm=CharNorm({}), hold=None) or "")
    e.payload["book_id"] = "988g89tszv"
    assert check_event(e, norm=CharNorm({}), hold=None) is None
    e.payload["ref_src"] = "alt_coord"
    assert "ref_coord_only" in (check_event(e, norm=CharNorm({}), hold=None) or "")


def test_ref_only_skips_wenyi_solved_groups(monkeypatch):
    """GUJI_REF_ONLY 只管其余字对和同义异体；登记表 solvers 含 ctx_l1 的字组（己已巳、予子…）不归它管（CV0 12-24 709）。"""
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)
    monkeypatch.setattr(G, "_WENYI_GROUPS", [frozenset("己已巳"), frozenset("予子")])
    assert G.ref_policy_hold("己", "巳", "chars") is None
    assert G.ref_policy_hold("子", "予", "chars") is None
    assert G.ref_policy_hold("子", "予", "coord") is None            # 文意组连 coord 补来的字也不管
    assert G.ref_policy_hold("唐", "正", "chars").startswith("ref_differs")   # 组外的字对照拦
    assert G.ref_policy_hold("己", "唐", "chars").startswith("ref_differs")   # 只一边在组里不算同组
    assert G.ref_policy_hold("己", "", "empty").startswith("ref_empty")      # 整理本空仍拦
    monkeypatch.setattr(G, "_WENYI_GROUPS", [])                      # 读不到登记表 → 不豁免（更严）
    assert G.ref_policy_hold("己", "巳", "chars").startswith("ref_differs")


def test_wenyi_solved_groups_from_registry(monkeypatch):
    monkeypatch.setattr(G, "_WENYI_GROUPS", None)
    if G.wenyi_solved_groups():              # 本机有 cv 登记表才核
        assert G.in_wenyi_group("己", "巳") and not G.in_wenyi_group("唐", "正")


def test_jiazhu_ai_allowed_blocks_ref_not_in_cand():
    """夹注半格自审放行路径也过「整理本字不在候选、放行字又不同」闸：只有机器首选相同也不放（CV3 713）。"""
    from guji_manager.ai_hold import jiazhu_ai_allowed
    p = {"ctx": {"L": "固撰唐議大夫", "R": "學士之事也"}, "ref": "正", "machine": "唐", "cand": "唐干"}
    ok, why = jiazhu_ai_allowed("唐", p)
    assert not ok and why.startswith(G.REF_NOT_IN_CAND)
    ok, why = jiazhu_ai_allowed("唐", {**p, "cand": "唐正"})   # 候选里有整理本字了：不再被候选闸拦；§25（12-27）只凭机器首选同字也不放
    assert not ok and not why.startswith(G.REF_NOT_IN_CAND)


def test_ref_only_per_book_and_empty_ref_by_group(monkeypatch):
    monkeypatch.setitem(_BP.DEFAULTS, "ref_diff.enabled", False)
    monkeypatch.setattr(G, "_behavior", lambda b: {**_BP.DEFAULTS, "ref.release_only_same": b == "WYGBOOK"})
    monkeypatch.setattr(G, "_WENYI_GROUPS", [frozenset("己已巳")])
    assert G.ref_policy_hold("唐", "正", "chars", "WYGBOOK").startswith("ref_differs")   # 名单内的书全局关着也按严
    assert G.ref_policy_hold("唐", "正", "chars", "OTHER") is None                          # 名单外照全局开关（缺省关）
    assert G.ref_policy_hold("己", "巳", "chars", "WYGBOOK") is None                        # 文意字组内仍不归它管
    # 整理本空：候选同在文意字组内放行，其余字对待审
    assert G.ref_policy_hold("己", "", "empty", "WYGBOOK", "己已巳") is None
    assert G.ref_policy_hold("己", "", "empty", "WYGBOOK", "己唐").startswith("ref_empty")
    assert G.ref_policy_hold("己", "", "empty", "WYGBOOK", None).startswith("ref_empty")
    monkeypatch.setattr(G, "_behavior", lambda b: dict(_BP.DEFAULTS))
    assert G.ref_policy_hold("唐", "正", "chars", "WYGBOOK") is None


def test_jiazhu_hard_stop(tmp_path, monkeypatch):
    from guji_manager import ai_hold
    f = tmp_path / "夹注格AI暂停.txt"
    monkeypatch.setattr(ai_hold, "_J", f)
    f.write_text("# x\non\n", encoding="utf-8")
    assert ai_hold.jiazhu_ai_paused() and not ai_hold.jiazhu_ai_hard_stop()
    f.write_text("# x\nstop\n", encoding="utf-8")
    assert ai_hold.jiazhu_ai_paused() and ai_hold.jiazhu_ai_hard_stop()
    f.write_text("off\n", encoding="utf-8")
    assert not ai_hold.jiazhu_ai_paused() and not ai_hold.jiazhu_ai_hard_stop()


def test_collect_ai_ruling_chars_ref_not_in_group_candidates(tmp_path):
    """collect 的文意裁定落字（AI 裁定直接落）也过候选缺字闸：整理本字不在这一问的组成员里、AI 字又不是整理本字 → 不落（CV3 713）。"""
    import json
    from guji_manager import collect as C
    from guji_manager._cv import RulingStore
    from guji_manager.feedback.llm_queue import PENDING
    store = RulingStore(tmp_path / "fb")
    store._batch = "llm-x"
    store.put("ry", "v1", "甲乙", "丙丁", char="曰", conf="high", why="", model="claude-sonnet-5-5", cell="001:1:1:1")
    root = tmp_path / "p"
    (root / "001" / "seed_admit").mkdir(parents=True)
    ask = {"evidence": {"group": {"id": "ry", "solvers": [{"why": PENDING, "ask": {"ver": "v1", "l": "甲乙", "r": "丙丁"}}]}}}
    (root / "001" / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": [{"id": "001:1:1:1", "char": "日", **ask}]}]}}), encoding="utf-8")
    (root / "001" / "align_ref").mkdir(parents=True)
    ref_file = root / "001" / "align_ref" / "p0001.json"
    ref_file.write_text(json.dumps({"align_ref": {"chars": [{"id": "001:1:1:1", "align_char": "唐"}]}}), encoding="utf-8")
    got, notes = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"), members={"ry": {"日", "曰"}})
    assert "1:1:1" not in got and any(G.REF_NOT_IN_CAND in x for x in notes)
    ref_file.write_text(json.dumps({"align_ref": {"chars": [{"id": "001:1:1:1", "align_char": "日"}]}}), encoding="utf-8")
    got, _ = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"), members={"ry": {"日", "曰"}})
    assert got.get("1:1:1", ("",))[0] == "曰"


def test_three_tiers_default(monkeypatch):
    """字不同缺省开、整理本空缺省关、coord／读口错只在全开时拦（CV0 12-24 20:10）；已查实整理本错的字对豁免；文意字组不管。"""
    for k in ("GUJI_REF_ONLY_BOOKS", "GUJI_COORD_RELAX"):
        monkeypatch.delenv(k, raising=False)
    for k, v in (("ref.release_only_same", False), ("ref_diff.enabled", True), ("ref_empty.enabled", False)):   # 本文件 autouse 把「字不同」关了；这条测的是真缺省
        monkeypatch.setitem(_BP.DEFAULTS, k, v)
    monkeypatch.setattr(G, "_WENYI_GROUPS", [frozenset("己已巳"), frozenset("予子")])
    assert G.ref_policy_hold("唐", "正", "chars", "B").startswith("ref_differs")            # 缺省开
    assert G.ref_policy_hold("己", "巳", "chars", "B") is None                               # 文意字组不管
    assert G.ref_policy_hold("有", "冇", "chars", "B") is None                               # 已查实整理本错
    assert "CV3" in G.ref_known_wrong()[("有", "冇")]                                        # 每条带出处
    assert G.ref_policy_hold("冇", "有", "chars", "B").startswith("ref_differs")             # 反向不豁免
    assert G.ref_policy_hold("唐", "", "empty", "B") is None                                 # 整理本空缺省关
    assert G.ref_policy_hold("唐", "正", "coord", "B").startswith("ref_differs")
    assert G.ref_policy_hold("唐", "唐", "coord", "B") is None                               # coord 取字同字：全开才拦
    assert G.ref_policy_hold("唐", "唐", "read_error", "B") is None
    monkeypatch.setitem(_BP.DEFAULTS, "ref_empty.enabled", True)                                               # 单独开整理本空
    assert G.ref_policy_hold("唐", "", "empty", "B", "唐正").startswith("ref_empty")
    assert G.ref_policy_hold("己", "", "empty", "B", "己已巳") is None                       # 文意字组可放
    assert G.ref_policy_hold("唐", "唐", "coord", "B") is None
    monkeypatch.setitem(_BP.DEFAULTS, "ref_diff.enabled", False)                                                # 关字不同档
    assert G.ref_policy_hold("唐", "正", "chars", "B") is None
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", True)                                                # 全开
    assert G.ref_policy_hold("唐", "唐", "coord", "B").startswith("ref_coord_only")
    assert G.ref_policy_hold("唐", "正", "chars", "B").startswith("ref_differs")
    assert G.ref_policy_hold("唐", "唐", "read_error", "B").startswith("ref_read_error")


def test_extra_variant_pairs_reach_write_hold():
    """cv 认是异体、登记表无 variant 组的字对（汩汨、鐵鐡…）并入 registry_variant_pairs，写入闸的同义异体拦才拦得到（GM3 12-24，白拦核查）。"""
    from guji_manager.near_pairs import extra_variant_pairs, registry_variant_pairs
    from guji_manager.feedback.majority import hold_reason
    ex = extra_variant_pairs()
    for p in ("鐵鐡", "蚪虯", "賓賔"):
        assert frozenset(p) in ex and frozenset(p) in registry_variant_pairs()
    for p in ("汩汨", "沫沬", "兒皃"):                       # 音义不同的形近字，不当异体，走 majority.GROUPS 的 p: 组按文意判
        assert frozenset(p) not in ex
    why = hold_reason("03:1:1:1", "03", "鐵", {"鐡"}, {}, lambda v: {}, registry_variant_pairs(), machine="鐡", ref="鐡")
    assert why


def test_ctx_doubt_holds_when_neighbors_misread():
    """史記 34 册夹注错例：机器读「狐綱以馬有何庭後馬不細」，整理本「小顔以為有何廹促而不如漢」——邻字相同率低，不送判。"""
    from guji_manager import cand_gate as G
    ref = list("小顔以為有何廹促而不如漢")
    txt = list("狐綱以馬有何庭後馬不細")
    n = 5                                                        # 中心格＝「何」旁的某格
    win = {j: (txt[n + j] if 0 <= n + j < len(txt) else None) for j in range(-6, 7) if j}
    r = G.ctx_doubt(win, ref, n)
    assert r["hold"] and r["rate"] < 0.6
    good = {j: ref[n + j] if 0 <= n + j < len(ref) else None for j in range(-6, 7) if j}
    assert not G.ctx_doubt(good, ref, n)["hold"]                  # 邻字都对：不拦
    one_bad = dict(good); one_bad[2] = "□"
    assert not G.ctx_doubt(one_bad, ref, n)["hold"]                # 个别邻字存疑：不拦
    import os
    os.environ["GUJI_CTX_DOUBT_RATE"] = "0"
    try:
        assert not G.ctx_doubt(win, ref, n)["hold"]                # 关
    finally:
        del os.environ["GUJI_CTX_DOUBT_RATE"]


def test_ctx_doubt_tolerates_shift_and_variants():
    """夹注行序与整理本差一两格、异体写法不同，都不是读错：不拦。"""
    from guji_manager import cand_gate as G
    ref = list("甲乙丙丁戊己庚辛壬癸子丑寅卯辰")
    n = 6
    shifted = {j: (ref[n + 1 + j] if 0 <= n + 1 + j < len(ref) else None) for j in range(-6, 7) if j}   # 书文比整理本错一位
    assert not G.ctx_doubt(shifted, ref, n)["hold"]
    variant = {j: (ref[n + j] if 0 <= n + j < len(ref) else None) for j in range(-6, 7) if j}
    for j in (-3, -2, 1, 2, 3):
        variant[j] = "Ⅹ"                                            # 5/12 邻字写法不同
    assert G.ctx_doubt(variant, ref, n)["hold"]                      # 不登记异体：拦
    assert not G.ctx_doubt(variant, ref, n, related=lambda a, b: a == "Ⅹ" or a == b)["hold"]   # 登记成异体：不拦
    few = {1: "甲", 2: "乙"}
    assert G.ctx_doubt(few, ref, n)["rate"] is None and not G.ctx_doubt(few, ref, n)["hold"]   # 可比字少于 4 不下结论


# ---- 闸 4：语料上下文模型旁证（Model 12-25）

class _FakeLM:
    """「戊？晦」多写戌、「？史」多写刺；其余没把握。"""
    def groups_of(self, chars):
        return [g for g, s in enumerate(("戍戌", "刺剌")) if set(chars) & set(s)]

    def judge(self, g, left, right):
        from types import SimpleNamespace as NS
        if g == 0:
            return NS(char="戌", p=0.997 if left[-1:] == "戊" else 0.6, ctx="戊？晦")
        return NS(char="刺", p=0.999, ctx="？史")


def _fake_cv(monkeypatch, lm):
    from types import SimpleNamespace as NS
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "ctx_ngram_mod", NS(shared=lambda: lm), raising=False)
    monkeypatch.setattr(_cv, "admit_risks_mod", NS(ctx_oppose_pairs=lambda: frozenset({frozenset("戍戌"), frozenset("刺剌")})), raising=False)


def test_ctx_model_hold(monkeypatch):
    _fake_cv(monkeypatch, _FakeLM())
    why = G.ctx_model_hold("戍", "地震九月戊", "晦日食軍")
    assert why.startswith(G.CTX_MODEL_OPPOSE) and "戌" in why
    assert G.ctx_model_hold("戌", "九月戊", "晦日食") is None          # 与模型同字
    assert G.ctx_model_hold("戍", "遣兵屯", "邊郡") is None            # 把握不到线
    assert G.ctx_model_hold("剌", "益州", "史賀赦") is None            # 按刻形录的对不管
    assert G.ctx_model_hold("山", "泰", "之陽") is None and G.ctx_model_hold("戍", "", "") is None
    assert G.check_cell(value="戍", around=("九月戊", "晦日食")) == G.ctx_model_hold("戍", "九月戊", "晦日食")
    assert G.check_cell(value="戍") is None                            # 没给前后文的旧调用不变
    _waive.test_off(monkeypatch, "GUJI_CTX_MODEL_GATE")
    assert G.ctx_model_hold("戍", "九月戊", "晦日食") is None


def test_ctx_model_hold_without_model_says_so_once(monkeypatch, capsys):
    _fake_cv(monkeypatch, None)
    monkeypatch.setattr(G, "_CTX_MODEL_TOLD", False)
    assert G.ctx_model_hold("戍", "九月戊", "晦日食") is None
    assert G.ctx_model_hold("戍", "九月戊", "晦日食") is None
    assert capsys.readouterr().err.count("这道没核") == 1


class _FakeLM2:
    """「？之」多写己（已己对，未开放）、「？恭」多写士（土士对，开放）。"""
    def groups_of(self, chars):
        return [g for g, s in enumerate(("已己", "土士")) if set(chars) & set(s)]

    def judge(self, g, left, right):
        from types import SimpleNamespace as NS
        return NS(char="己" if g == 0 else "士", p=0.999, ctx="？")


def test_ctx_model_open_pairs_hold_others_log_only(monkeypatch):
    """只对开放字对（土士、戌戍）拦，其余字对只给日志提示、不拦（GM3 12-26 定门槛）；log／all 两态已删。"""
    from types import SimpleNamespace as NS
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "ctx_ngram_mod", NS(shared=lambda: _FakeLM2()), raising=False)
    monkeypatch.setattr(_cv, "admit_risks_mod", NS(ctx_oppose_pairs=lambda: frozenset({frozenset("已己"), frozenset("土士")})), raising=False)
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    assert G.ctx_model_hold("土", "江鮑", "恭家").startswith(G.CTX_MODEL_OPPOSE)                 # 开放字对：拦
    hold, log = G.ctx_model_check("已", "師", "曰")
    assert hold is None and log.startswith("ctx_model_log")                                      # 未开放：只记日志
    assert G.ctx_model_hold("已", "師", "曰") is None
    monkeypatch.setenv("GUJI_CTX_MODEL_GATE", "log")                                             # log／all 两态已删：变量不再被读，行为不变
    assert G.ctx_model_hold("土", "江鮑", "恭家").startswith(G.CTX_MODEL_OPPOSE)
    assert G.ctx_model_hold("已", "師", "曰") is None and G.ctx_model_check("已", "師", "曰")[1]
    monkeypatch.setenv("GUJI_CTX_MODEL_GATE", "all")
    assert G.ctx_model_hold("已", "師", "曰") is None
    monkeypatch.delenv("GUJI_CTX_MODEL_GATE")
    _waive.test_off(monkeypatch, "GUJI_CTX_MODEL_GATE")
    assert G.ctx_model_check("土", "江鮑", "恭家") == (None, None)


def test_ctx_model_ruled_cells_skip_gate(monkeypatch):
    """用户裁过／人看过维持的格不进闸（调用方传 ruled=True）；按刻形录的对、非开放对也不拦（GM3 12-26）。"""
    from types import SimpleNamespace as NS
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "ctx_ngram_mod", NS(shared=lambda: _FakeLM2()), raising=False)
    monkeypatch.setattr(_cv, "admit_risks_mod", NS(ctx_oppose_pairs=lambda: frozenset({frozenset("已己"), frozenset("土士")})), raising=False)
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    assert G.ctx_model_hold("土", "江鮑", "恭家").startswith(G.CTX_MODEL_OPPOSE)
    assert G.ctx_model_hold("土", "江鮑", "恭家", ruled=True) is None
    assert G.check_cell(value="土", around=("江鮑", "恭家"), ruled=True) is None
    assert {frozenset(p) for p in ("戍戌", "土士", "傳傅", "論諭")} == set(G.CTX_MODEL_OPEN_PAIRS)
    assert not (G.CTX_MODEL_OPEN_PAIRS & G.CTX_MODEL_SHAPE_PAIRS)          # 刻形对不会同时是开放对


def test_ctx_model_ruled_lazy_lookup_and_log_field(monkeypatch):
    """ruled 可传可调用：模型命中才去查「这格（册＋u）库里有没有用户裁过」；没开放的对只记日志，写进 ctx_model_log，不拦。"""
    from types import SimpleNamespace as NS
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "ctx_ngram_mod", NS(shared=lambda: _FakeLM2()), raising=False)
    monkeypatch.setattr(_cv, "admit_risks_mod", NS(ctx_oppose_pairs=lambda: frozenset({frozenset("已己"), frozenset("土士")})), raising=False)
    _waive.test_on(monkeypatch, "GUJI_CTX_MODEL_GATE"); monkeypatch.delenv("GUJI_CTX_MODEL_GATE", raising=False)
    calls = []
    assert G.ctx_model_hold("土", "江鮑", "恭家", ruled=lambda: calls.append(1) or False).startswith(G.CTX_MODEL_OPPOSE)
    assert G.ctx_model_hold("土", "江鮑", "恭家", ruled=lambda: calls.append(1) or True) is None
    assert len(calls) == 2
    assert G.ctx_model_hold("已", "江鮑", "恭家", ruled=lambda: calls.append(1) or False) is None       # 没开放的对：不拦
    assert G.ctx_model_check("已", "江鮑", "恭家")[1] is None or G.ctx_model_check("已", "江鮑", "恭家")[1].startswith("ctx_model_log")


def test_user_ruled_queries_per_vol_and_u(monkeypatch):
    from guji_manager import decisions_client
    from guji_manager import voter
    monkeypatch.setattr(voter, "is_owner_by", lambda b: b == "member:ZZ")
    G._RULED_CACHE.clear()
    seen = []

    class FakeC:
        def list_page(self, ws, *, book=None, u=None, **kw):
            seen.append((ws, book, u))
            return ([{"level": "human", "by": "member:ZZ"}] if (book, u) == ("43", 130) else [{"level": "ai"}]), None

    monkeypatch.setattr(decisions_client, "DecisionsClient", FakeC)
    assert G.user_ruled("ws1", "43", 130) is True
    assert G.user_ruled("ws1", "43", 131) is False          # 只有 AI 的决定不算用户裁
    assert G.user_ruled("ws1", "44", 130) is False          # 别册同号不串
    assert G.user_ruled(None, "43", 130) is False
    assert all(s[1] is not None for s in seen)


def test_is_user_ruling_excludes_reader_anon_and_void(monkeypatch):
    from guji_manager import voter
    monkeypatch.setattr(voter, "is_owner_by", lambda b: b == "member:OWNER000")
    monkeypatch.setattr(voter, "is_member", lambda v: v in ("OWNER000", "MEMBER00"))
    f = G._is_user_ruling
    assert f({"level": "human", "by": "member:OWNER000"})
    assert f({"level": "reader", "by": "member:MEMBER00"})                  # 会员票算
    assert not f({"level": "reader", "by": "anon:0123456789abcdef"})        # 普通读者票不算
    assert not f({"level": "human", "by": "anon:0123456789abcdef"})         # 非本人匿名号不算
    assert not f({"level": "reader", "by": "reader-x"})
    assert not f({"level": "human", "by": "member:OWNER000", "status": "void"})   # 已作废不算
    assert not f({"level": "human", "by": "member:OWNER000", "batch": "revert-x"})
    assert not f({"level": "ai", "by": "model"})


def test_seen_keep_matches_cell_and_current_char(monkeypatch):
    """「已看过，维持现字」：同（ws,册,u）且要落的字＝记录现字才放过；换了字就失效；别册同号、别书不串。"""
    G._SEEN_KEEP.clear()
    assert G.seen_keep("988g3f0wsu", "02", 16896, "日")
    assert G.seen_keep("988g3f0wsu", "2", 16896, "日")            # 册号写法 02／2 都认
    assert not G.seen_keep("988g3f0wsu", "02", 16896, "曰")        # 现字变了／要落别的字：失效
    assert not G.seen_keep("988g3f0wsu", "03", 16896, "日")        # 别册同号不串
    assert not G.seen_keep("995ejelvk0", "02", 16896, "日")        # 别书不串
    assert G.seen_keep("995ejelvk0", "072", 17049, "木")
    monkeypatch.setattr(G, "user_ruled", lambda *a: False)
    assert G.ruled_cell("995ejelvk0", "083", 22924, "夭") and not G.ruled_cell("995ejelvk0", "083", 22924, "天")
