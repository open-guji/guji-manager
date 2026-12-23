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
