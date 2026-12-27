from guji_manager import account_release as A


def _row(ws, vol, grain, key, st, why):
    return ["书", ws, vol, grain, key, st, why, "x", "y", "t", "w"]


def test_plan_removes_only_matching_reason():
    rows = [_row("w", "1", "页", "5", "已知错位", "错位A"), _row("w", "1", "页", "5", "换图待核", "换图B"), _row("w", "1", "页", "6", "已知错位", "z")]
    keep, gone = A.plan(rows, [("w", "1", "页", "5", "换图")])
    assert len(gone) == 1 and gone[0][5] == "换图待核" and len(keep) == 2      # 同页另一原因仍在，这页仍停
    keep, gone = A.plan(rows, [("w", "01", "页", "5", "")])
    assert len(gone) == 2 and len(keep) == 1                                  # 不写原因片段＝该页全部行
