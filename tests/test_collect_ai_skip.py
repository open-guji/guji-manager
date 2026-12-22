from guji_manager.collect import ai_blocked_by_skip


SKIP = {"88:1:2a": {"event": "e1", "ts": "2026-12-03T00:00:00Z", "prev": "筵"}}


def test_ai_char_older_than_skip_not_landed():
    # 撤回型 skip：AI 裁定在 skip 之前 → 不落回去
    assert ai_blocked_by_skip("88:1:2a", SKIP, {"88:1:2a": "2026-12-01T00:00:00Z"}) is True


def test_ai_char_newer_than_skip_can_land():
    # 先跳过、之后又重判出新的 AI 裁定 → 新裁定能落
    assert ai_blocked_by_skip("88:1:2a", SKIP, {"88:1:2a": "2026-12-05T00:00:00Z"}) is False


def test_unknown_ai_ts_is_conservative_and_other_cells_untouched():
    assert ai_blocked_by_skip("88:1:2a", SKIP, {}) is True and ai_blocked_by_skip("88:1:2a", SKIP, None) is True
    assert ai_blocked_by_skip("88:1:3a", SKIP, {"88:1:3a": "2026-12-01T00:00:00Z"}) is False
    assert ai_blocked_by_skip("88:1:2a", {}, {}) is False and ai_blocked_by_skip("88:1:2a", None) is False
