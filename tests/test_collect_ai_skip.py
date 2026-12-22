from guji_manager.collect import ai_blocked_by_skip


def test_ai_char_not_landed_on_human_skip_cell():
    hc_skip = {"88:1:2a": {"event": "e1", "ts": "2026-12-03T00:00:00Z", "prev": "筵"}}
    assert ai_blocked_by_skip("88:1:2a", hc_skip) is True
    assert ai_blocked_by_skip("88:1:3a", hc_skip) is False
    assert ai_blocked_by_skip("88:1:2a", {}) is False and ai_blocked_by_skip("88:1:2a", None) is False
