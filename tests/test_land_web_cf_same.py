"""land-web --cell-file：点名格书文都已是这个字时 ready 为空，事件照写（QTW 12-25）。

回归：以前 ``if not apply or not ready`` 提前返回，同字格的 AI 放行事件一条都没写出（events_new 0）。
"""
from guji_manager import land_web as L


def test_cf_same_only_still_writes_events():
    assert L.nothing_to_write(True, [], [{"_vol": "050", "u": 1359}]) is False


def test_dry_run_never_writes():
    assert L.nothing_to_write(False, [{"u": 1}], [{"_vol": "050"}]) is True


def test_nothing_at_all_returns_early():
    assert L.nothing_to_write(True, [], []) is True
    assert L.nothing_to_write(True, [], [{"u": 1}]) is True      # 没有册的 cf_same 不算（cf 里也会被滤掉）


def test_ready_votes_write():
    assert L.nothing_to_write(True, [{"u": 1}], []) is False
