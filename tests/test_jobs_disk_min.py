"""decide 类 bench 单带领单磁盘下限 disk_min_gb（#30311：整库嵌入吃 5–6GB，只剩 5GB 的机器写满盘）。"""
import pytest

from guji_manager.jobs import spec


def _b(bid, **kw):
    return spec.normalize({"kind": "bench", "bench": {"id": bid, "book": "96mid1ogzk", "vols": ["01"]}, "cv": "v0.12.11", **kw})


def test_decide_gets_default_floor():
    assert _b("decide")["disk_min_gb"] == spec.DECIDE_DISK_MIN_GB
    assert _b("decide-groups")["disk_min_gb"] == 15.0


def test_other_bench_has_no_floor_and_hash_unchanged():
    assert "disk_min_gb" not in _b("cut-2d")
    a, b = _b("decide"), _b("decide", disk_min_gb=30)
    assert b["disk_min_gb"] == 30.0 and spec.spec_hash(a) == spec.spec_hash(b)   # 只管领单，不改计算指纹


def test_bad_value_rejected():
    with pytest.raises(spec.SpecError):
        _b("decide", disk_min_gb="很多")


def test_pick_sql_has_floor_param_after_heavy_args():
    from guji_manager.jobs import store_d1
    n = 10 + 2 * len(store_d1.HEAVY_STEPS)
    assert f"disk_min_gb'), 0) <= ?{n}" in store_d1._PICK
    stmts = store_d1._claim_stmts("t", "w", None, None, None, None, 5)
    assert len(stmts[0][1]) == n + 1    # 参数个数＝最大占位号（n+1 是本机没装的包，spec.needs_deps 用）
    assert f"json_each(?{n + 1})" in store_d1._PICK


def test_reclaim_own_reports_only_own_jobs():
    """12-22 cc-B-13 上线把 srv-gcp-1 的 #30328 报成「本执行方上个进程没收尾的」：只报 worker 相同的。"""
    from guji_manager.jobs.store_d1 import own_reaped
    res = [None,
           [{"id": 1, "job_id": 30328, "worker": "srv-gcp-1"}, {"id": 2, "job_id": 30400, "worker": "cc-B-13"}],
           [{"id": 30328, "status": "queued"}, {"id": 30400, "status": "queued"}]]
    assert own_reaped(res, "cc-B-13") == [(30400, "queued")]
    assert own_reaped(res, "cc-C-1") == []
