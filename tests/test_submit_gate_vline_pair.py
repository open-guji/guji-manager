"""vline_overrides 两点写法（[x_上, x_下]，cv ≥0.12.25）：旧 cv 拦，新 cv／单数字／后面步起跑放行；换版换算工具认两点。"""
from guji_manager.jobs import submit_gate as SG

PAIR = [("册 yaml", {"params": {"border_detect": {"vline_overrides": {"5": [100, [200, 210]]}}}})]
PLAIN = [("册 yaml", {"params": {"border_detect": {"vline_overrides": {"5": [100, 200]}}}})]


def _run(ref, layers, steps=None, extra=()):
    res = SG.GateResult()
    SG.vline_pair_check({"steps": steps or {}}, ref, "0" * 40, list(layers), list(extra), "v1", res)
    return res.problems


def test_blocks_old_cv():
    p = _run("v0.12.23", PAIR)
    assert p and "两点写法" in p[0] and "页 5" in p[0]


def test_passes_new_cv_plain_or_late_step():
    assert _run("v0.12.25", PAIR) == [] and _run("v0.12.26", PAIR) == []
    assert _run("v0.12.23", PLAIN) == []
    assert _run("v0.12.23", PAIR, steps={"from": "char_decide"}) == []


def test_job_override_layer_also_checked():
    assert _run("v0.12.23", [], extra=[("单子 override", {"params": PAIR[0][1]["params"]})])


def test_rebase_handles_pair():
    import yaml
    from tests.tools.zhengli import test_zhengli_rebase_book_yaml as T
    from tools.zhengli import rebase_book_yaml as R
    y = T.YAML.replace("1: [", "2: [[100, 110], 300]   # 两点\n    1: [", 1) if "1: [" in T.YAML else None
    assert y
    new, ch = R.rebase_yaml_text(y, "43", T.table())
    v = yaml.safe_load(new)["params"]["border_detect"]["vline_overrides"]
    assert isinstance(v[2][0], list) and len(v[2][0]) == 2 and isinstance(v[2][1], int)


def test_bench_gold_check_skips_non_bench_and_warns_without_cv():
    """bench 金标预检：非 bench 单不查；读不到 cv 只告警不拦。"""
    assert SG.bench_gold_check({"kind": "rerun", "book": "1"}).problems == []
    r = SG.bench_gold_check({"kind": "bench", "bench": {"id": "cut-2d", "book": "x"}, "cv": "z"})
    assert r.problems == [] and r.warnings
