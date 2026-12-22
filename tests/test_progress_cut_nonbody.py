"""看板把切字兜底判的非正文拒列（col_kind_src=cut）与第一步判的真版心分开计数（四层守恒监控 P0-3）。"""
from guji_manager.report import progress as P


def test_is_cut_nonbody_splits_layout_banxin_from_cut_fallback():
    assert P.is_cut_nonbody("未过交接闸: non_body_column：第一步没判出类型，切字兜底判定本列位是版心，非正文——…")
    assert P.is_cut_nonbody("non_body_column：第一步没判出类型，切字兜底判定本列位是 split（一列被假竖线劈开的半列）")
    assert not P.is_cut_nonbody("未过交接闸: non_body_column：Step1 判定本列位是版心，非正文")        # 第一步判的真版心
    assert not P.is_cut_nonbody("弹性 DP 无解")
    assert not P.is_cut_nonbody(None)


def test_cut_nonbody_is_counted_but_not_a_todo():
    assert "cols_cut_nonbody" in P.COLS and "cols_cut_nonbody" not in P.TODO
