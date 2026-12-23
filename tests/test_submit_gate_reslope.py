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
