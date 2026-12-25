"""交单预检：目标 cv 对语料底库的硬要求（v0.12.31 没有配套底库，换 v0.12.32；≥v0.12.32 要底库 ≥b48）。"""
from guji_manager.jobs import submit_gate as SG


def _run(ref, g):
    res = SG.GateResult()
    SG.cv_base_floor_check(ref, "0" * 40, g, "v1", 7, res)
    return res.problems


def test_v01231_tells_to_switch():
    p = _run("v0.12.31", 48)
    assert p and "v0.12.32" in p[0] and "没有配套" in p[0]


def test_v01232_needs_b48():
    p = _run("v0.12.32", 47)
    assert p and "b48" in p[0] and "b47" in p[0] and "CorpusDrift" in p[0]
    assert _run("v0.12.32", 48) == [] and _run("v0.12.33", 49) == []


def test_older_cv_and_unknown_pass():
    assert _run("v0.12.30", 47) == []
    assert _run("deadbeef", 40) == []              # 认不出版本不核（逐文件 sha 比对兜底）
    assert _run("v0.12.32", None) == []            # 读不出底库号不核


def test_v01234_is_skipped_use_v01235():
    p = _run("v0.12.34", 49)
    assert p and "v0.12.35" in p[0] and "夹注读序" in p[0]
    assert _run("v0.12.35", 49) == [] and "b49" in _run("v0.12.35", 48)[0]
