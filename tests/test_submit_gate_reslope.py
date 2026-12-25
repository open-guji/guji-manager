from guji_manager.jobs import submit_gate as SG


def _run(ref, layers=(), extra=(), steps=None):
    res = SG.GateResult()
    SG.reslope_check({"steps": steps or {}}, ref, list(layers), list(extra), "v1", res)
    return res.warnings


def test_warns_on_0_12_17_without_false():
    w = _run("v0.12.17")
    assert w and "bottom_bar_reslope" in w[0]


def test_silent_when_false_or_other_version_or_late_step():
    off = [("册 yaml", {"params": {"border_detect": {"bottom_bar_reslope": False}}})]
    assert _run("v0.12.17", off) == []
    assert _run("v0.12.17", extra=[("单子 params", {"border_detect": {"bottom_bar_reslope": False}})]) == []
    assert _run("v0.12.18") == [] and _run("v0.12.16") == []
    assert _run("v0.12.17", steps={"from": "char_decide"}) == []
    assert _run("v0.12.17", [("册 yaml", {"params": {"border_detect": {"bottom_bar_reslope": True}}})])


def _pm(pages, pm="strict", steps=None):
    res = SG.GateResult()
    SG.pagemap_check({"pages": pages, "steps": steps or {}}, [("册 yaml", {"params": {"row_segment": {"page_map": pm}}})], [], "104", res)
    return res.warnings


def test_pagemap_strict_single_page_warns_not_blocks():
    w = _pm("132")
    assert w and "132" in w[0] and "130-134" in w[0]
    assert _pm("132-134") == [] and _pm("all") == [] and _pm("132", pm="loose") == []
    assert _pm("132", steps={"from": "char_decide"}) == []          # 不重跑 row_segment：不相干


def _lay(pipeline, layers, waivers=None):
    res = SG.GateResult()
    spec = {"pipeline": pipeline, **({"waivers": waivers} if waivers else {})}
    SG.layout_check(spec, layers, {}, "01", res)
    return res


def test_layout_mismatch_rejected_when_book_writes_layout():
    """12-23 CV0：keben_body_v2 交字貫 vol01（layout: free），册配置被静默盖掉。"""
    free = [("册 yaml", {"layout": "free"})]
    r = _lay("keben_body_v2", free)
    assert r.problems and "free" in r.problems[0] and "grid" in r.problems[0] and "guji_default" in r.problems[0]
    assert not _lay("keben_free", free).problems and not _lay("guji_default@free", free).problems
    assert not _lay("guji_default", free).problems                        # 版式取册配置
    r = _lay("keben_body_v2", free, {"layout": {"by": "x", "why": "对照"}})
    assert not r.problems and r.warnings and "已放行" in r.warnings[0]


def test_layout_unwritten_only_warns_and_same_layout_silent():
    assert not _lay("keben_body_v2", [("册 yaml", {"layout": "grid"})]).warnings
    r = _lay("keben_body_v2", [("册 yaml", {"pipeline": "keben_free"})])      # 旧册只写旧 pipeline:：推出 free，只告警
    assert not r.problems and r.warnings
    r = _lay("keben_body_v2", [("册 yaml", {"seg_set": "beixing"})])
    assert not r.problems and r.warnings
    assert not _lay("keben_body_v2", [("册 yaml", {})]).warnings and not _lay("keben_body_v2", [("册 yaml", {})]).problems


def test_claim_sql_filters_needs_deps(monkeypatch):
    from guji_manager.jobs import store_d1 as S
    assert "needs_deps" in S._PICK and S._local_missing_deps() is not None


def test_no_auto_main_reason_and_runner_reason():
    import argparse
    from guji_manager import cli_products as C
    from guji_manager.jobs import runner as R
    ns = lambda **k: argparse.Namespace(**{"no_main": None, "pages": "all", "steps": None, **k})
    assert C._no_auto_main_reason(ns()) is None                         # 正常首包照旧
    assert C._no_auto_main_reason(ns(no_main=True)) and C._no_auto_main_reason(ns(no_main="回放"))== "回放"
    assert "部分页" in C._no_auto_main_reason(ns(pages="4,8")) and "部分步" in C._no_auto_main_reason(ns(steps="a,b"))
    assert R._no_main_reason({"steps": {"from": None, "to": None}}) is None
    assert "没跑到定字" in R._no_main_reason({"steps": {"from": None, "to": "row_segment"}, "pipeline": "guji_default"})
    assert R._no_main_reason({"output": {"no_main": "回放"}}) == "回放" and R._no_main_reason({"compare_to": "main"})
