"""12-11：每个待审原因都要写「下一步」（谁、怎么做），pending-stats 报告带出（Sheldon：每个原因都有明确的下一步）。"""
from guji_manager.review.pending_reason import PendingReason, specs


def test_every_reason_has_next_step():
    missing = [r.value for r in PendingReason if not specs()[r].next.strip()]
    assert not missing, f"pending_reasons.yaml 里这些原因没写 next（下一步：谁、怎么做）：{missing}"


def test_pending_stats_report_shows_next_and_stage_warning():
    from guji_manager import pending_stats as ps
    s = {"n": 10, "by_reason": {"stage_missing": 4, "unknown": 1, "seg_defect": 5}}
    out = "\n".join(ps.render_reasons(s, None))
    assert "下一步" in out and "按 detail 补件" in out
    assert "先补件、补规则再看别的数字" in out and "管线缺件（stage_missing）4 格" in out
