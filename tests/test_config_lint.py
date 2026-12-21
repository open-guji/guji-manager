# -*- coding: utf-8 -*-
"""config lint／new-book check（WYG 12-20 复盘 P0-H）：纯函数用合成 layers 测，零命中与没扫要分得开。"""
from __future__ import annotations

import json

from guji_manager import config_lint as cl

GROUP = ("组 wenyuange@24", {"expected_cols": 8, "params": {"cut_gate": {"seam_band_erase": True}}})
BASE = ("基础配置", {"groups": {"config": "wenyuange@24", "glyph": ["wyg"]}, "cv_version": "0.11.29"})


def row(rows, rule):
    return next(r for r in rows if r.rule == rule)


def test_l1_declared_missing_and_zero():
    layers = [GROUP, BASE, ("册 yaml", {"id": "07"})]
    r = row(cl.lint_vol("07", layers, switch_rows=2), "L1")
    assert r.status == "hit" and r.is_error and "没写 `page_switches:`" in r.note
    assert row(cl.lint_vol("07", layers, switch_rows=0), "L1").status == "na"
    assert row(cl.lint_vol("07", layers, switch_rows=None), "L1").status == "skip"   # 没读到表＝没扫，不是零命中
    ok = [GROUP, BASE, ("册 yaml", {"id": "07", "page_switches": "page_switches.jsonl"})]
    assert row(cl.lint_vol("07", ok, switch_rows=2, switch_file_ok=True), "L1").status == "ok"
    assert row(cl.lint_vol("07", ok, switch_rows=2, switch_file_ok=False), "L1").status == "hit"


def test_l2_roster_em_and_period_prior():
    base = {"id": "03", "page_kinds": {"roster_cols": {2: [3, 4]}}}
    r = row(cl.lint_vol("03", [BASE, ("册 yaml", base)]), "L2")
    assert r.status == "hit" and "roster_em" in r.note
    fixed = {**base, "params": {"row_segment": {"roster_em": 135}}}
    assert row(cl.lint_vol("03", [BASE, ("册 yaml", fixed)]), "L2").status == "ok"
    pp = {"id": "03", "period_prior": 118}
    r = row(cl.lint_vol("03", [BASE, ("册 yaml", pp)]), "L2")
    assert r.status == "hit" and "period_prior_tol_kinds" in r.note
    pp["params"] = {"column_geometry": {"period_prior_tol_kinds": ["body"]}}
    assert row(cl.lint_vol("03", [BASE, ("册 yaml", pp)]), "L2").status == "ok"
    assert row(cl.lint_vol("03", [BASE, ("册 yaml", {"id": "03"})]), "L2").status == "na"


def test_l3_same_value_and_l3b_override():
    vol = {"id": "01", "expected_cols": 8, "params": {"cut_gate": {"seam_band_erase": True}},
           "chars_per_line": 21}
    rows = cl.lint_vol("01", [GROUP, BASE, ("册 yaml", vol)])
    r3 = row(rows, "L3")
    assert r3.status == "hit" and r3.n == 2 and any("expected_cols" in i for i in r3.items)
    assert row(rows, "L3b").status == "ok"
    vol2 = {"id": "01", "params": {"cut_gate": {"seam_band_erase": False}}}
    rows = cl.lint_vol("01", [GROUP, BASE, ("册 yaml", vol2)])
    assert row(rows, "L3").status == "ok"
    r = row(rows, "L3b")
    assert r.status == "hit" and not r.is_error                   # 信息级，不计错误
    assert not any(x.is_error for x in rows if x.rule == "L3b")


def test_l4_cv_floor_and_not_scanned():
    layers = [GROUP, BASE, ("册 yaml", {"id": "01", "cv_version": "0.10.62"})]
    assert row(cl.lint_vol("01", layers, group_cv={"组 wenyuange@24": "0.11.28"}), "L4").status == "hit"
    assert row(cl.lint_vol("01", [GROUP, BASE], group_cv={"组 wenyuange@24": "0.11.28"}), "L4").status == "ok"
    assert row(cl.lint_vol("01", [GROUP, BASE], group_cv={"组 wenyuange@24": False}), "L4").status == "skip"
    assert row(cl.lint_vol("01", [BASE]), "L4").status == "na"
    nopin = [GROUP, ("基础配置", {"groups": {"config": "wenyuange@24"}})]
    assert row(cl.lint_vol("01", nopin, group_cv={"组 wenyuange@24": "0.11.28"}), "L4").status == "skip"


def test_group_cv_min_parse():
    assert cl.group_cv_min("v24=…；要cv>=0.11.28") == "0.11.28"
    assert cl.group_cv_min("# 要 cv ≥0.11.28（…0.11.27 及以前…）") == "0.11.28"
    assert cl.group_cv_min("无要求") is None
    assert cl.group_cv_min("cv≥0.10.57 的键；要 cv ≥0.11.26") == "0.11.26"


def test_every_rule_row_always_written():
    rows = cl.lint_vol("01", [GROUP, BASE, ("册 yaml", {"id": "01"})], switch_rows=0)
    assert {r.rule for r in rows} == set(cl.RULES)               # 零命中也写一行
    txt = cl.render_lint(rows, ["01"], [])
    assert "| L2 " in txt and "零命中" in txt


def test_render_collapses_same_hits():
    vol = {"id": "01", "expected_cols": 8}
    rows = []
    for v in ("01", "02", "03", "05"):
        rows += cl.lint_vol(v, [GROUP, BASE, ("册 yaml", {**vol, "id": v})])
    txt = cl.render_lint(rows, ["01", "02", "03", "05"], [])
    assert "L3 命中（册 01–03、05）" in txt


def test_new_book_checks_pass_and_fail():
    good = [GROUP, ("基础配置", {"groups": {"config": "wenyuange@24", "glyph": ["wyg"]}, "cv_version": "0.11.29",
                              "references": [{"file": "x.txt"}], "glyph_pin": "g1",
                              "params": {"align_ref": {"page_pins": "page_pins.jsonl"}}}),
            ("册 yaml", {"id": "01", "page_switches": "page_switches.jsonl"})]
    cs = {c.name: c for c in cl.new_book_checks(good, pins_file_exists=True, lint_errors=0)}
    assert all(c.status == "pass" for c in cs.values()), {k: (c.status, c.note) for k, c in cs.items()}
    bad = [("基础配置", {"groups": {"config": "wenyuange@23", "glyph": ["wyg"]}, "cv_version": "0.11.20",
                      "references": [{"file": "x.txt"}]}), ("册 yaml", {"id": "01"})]
    cs = {c.name: c for c in cl.new_book_checks(bad, lint_errors=3, ws_borrow=[])}
    assert cs["组配置已钉"].status == "fail" and cs["cv_version 已钉"].status == "fail"
    assert cs["参校本逐页钉位 page_pins"].status == "fail" and cs["借库已定"].status == "fail"
    assert cs["config lint 无错误"].status == "fail"
    nogroup = {c.name: c for c in cl.new_book_checks([("册 yaml", {"id": "x"})])}
    assert nogroup["组配置已钉"].status == "fail" and nogroup["参校本逐页钉位 page_pins"].status == "skip"


def test_run_lint_on_dir(tmp_path, monkeypatch):
    """读文件路径：数据目录里一册、页开关表一行 → L1 命中；没有页开关表 → L1 没扫。"""
    (tmp_path / "books").mkdir()
    (tmp_path / "corpus").mkdir()
    (tmp_path / "books" / "07.yaml").write_text("id: '07'\ncv_version: '0.11.29'\n", encoding="utf-8")
    (tmp_path / "corpus" / "page_switches.jsonl").write_text(
        json.dumps({"book": "07", "step": "cut_gate", "pages": [1], "set": {}, "why": "t"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(cl, "data_dir", lambda ws: tmp_path)
    rows, seen, bad = cl.run_lint(None)
    assert seen == ["07"] and not bad
    assert row(rows, "L1").status == "hit"
    (tmp_path / "corpus" / "page_switches.jsonl").unlink()
    rows, _, _ = cl.run_lint(None)
    assert row(rows, "L1").status == "skip"


def test_allow_marks_but_keeps_listing():
    layers = [GROUP, BASE, ("册 yaml", {"id": "07"})]
    rows = cl.lint_vol("07", layers, switch_rows=2) + cl.lint_vol("08", layers, switch_rows=1)
    cl.apply_allow(rows, cl.parse_allow("L1:07  # 三国志线刻意不声明旧行\nL3:*"))
    l1 = {r.vol: r for r in rows if r.rule == "L1"}
    assert l1["07"].allowed and not l1["07"].is_error and l1["08"].is_error
    assert "已放行" in cl.render_lint([l1["07"]], ["07"], [])
    assert cl.parse_allow("L1:04-06") == {("L1", "04"), ("L1", "05"), ("L1", "06")}


def test_new_book_borrow_unknown_is_skip():
    layers = [("基础配置", {"groups": {"config": "wenyuange@24", "glyph": ["wyg"]}, "cv_version": "0.11.29"}), ("册 yaml", {"id": "01"})]
    cs = {c.name: c for c in cl.new_book_checks(layers, ws_borrow=None)}
    assert cs["借库已定"].status == "skip"
    assert {c.name: c for c in cl.new_book_checks(layers, ws_borrow=[])}["借库已定"].status == "fail"
    assert {c.name: c for c in cl.new_book_checks(layers, ws_borrow=[{"from": "glyphlib-wyg-v1"}])}["借库已定"].status == "pass"


def test_l5_period_prior_juanshou():
    base = {"period_prior": 118, "params": {"column_geometry": {"period_prior_tol_kinds": ["body"]}}}
    r = cl.rule_l5("20", base, [60, 132])
    assert r.status == "hit" and r.n == 2
    ok = {**base, "page_kinds": {"juanshou": [60, 132]}}
    assert cl.rule_l5("20", ok, [60, 132]).status == "ok"
    assert cl.rule_l5("20", ok, None).status == "skip"            # 没取主包＝没扫，不是零命中
    assert cl.rule_l5("20", {"period_prior": 118}, [60]).status == "na"   # tol_kinds 没开：不回拉
    assert cl.rule_l5("20", {}, [60]).status == "na"


def test_scan_period_deviation(tmp_path):
    import json as _j
    d = tmp_path / "20" / "cut_gate"; d.mkdir(parents=True)
    for p, per, fp in ((60, 95.5, False), (61, 117.0, False), (2, 118.0, True), (132, 70.0, False)):
        (d / f"p{p:04d}.json").write_text(_j.dumps({"gate_manifest": {"period": per, "period_from_prior": fp}}), encoding="utf-8")
    assert cl.scan_period_deviation(tmp_path / "20", 118.0) == [60, 132]
    assert cl.scan_period_deviation(tmp_path / "nope", 118.0) is None
