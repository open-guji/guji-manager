from guji_manager import round_check as RC


def _r(i, book, status="succeeded", verdict="通过", reg=0, lost=0, pend=5):
    return {"册": book, "任务": i, "状态": status, "结论": verdict, "gate": "过", "回退列": reg, "人裁掉格": lost, "待审": pend,
            "候选包": "cA", "main": "m"}


def test_merge_segments_sums_and_ands():
    rows = [_r(1, "05"), _r(2, "05", reg=2, lost=3, verdict="不能标main"), _r(3, "06")]
    out = RC.merge_segments(rows, say=lambda *_: None)
    assert len(out) == 1 and out[0]["册"] == "05"
    assert out[0]["回退列"] == 2 and out[0]["人裁掉格"] == 3 and out[0]["待审"] == 10
    assert out[0]["结论"] == "不能标main" and out[0]["任务"] == "1+2"
    ok = RC.merge_segments([_r(1, "05"), _r(2, "05")], say=lambda *_: None)
    assert ok[0]["结论"] == "通过"
    bad = RC.merge_segments([_r(1, "05"), _r(2, "05", status="failed")], say=lambda *_: None)
    assert bad[0]["结论"] == "不能标main"
