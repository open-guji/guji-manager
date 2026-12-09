"""圈号○等符号格：整理本这位空＋机器字∈口囗□日四或库前三含○，归 symbol_cell，不被格框小（frag）归 seg_defect/clipped。"""
from guji_manager.review.pending_reason import PendingReason as R
from guji_manager.review.reasons import Cell, Context, classify, detail_of


def _cell(**kw):
    base = dict(id="史記:17:3:5", char="口", ref="", cands=[["口", 0.97], ["○", 0.96], ["囗", 0.9]], frag=True)
    base.update(kw)
    return Cell(**base)


def test_circle_frag_is_symbol_not_seg_defect():
    c = _cell()
    assert classify(c, Context()) is R.SYMBOL_CELL
    assert detail_of(R.SYMBOL_CELL, c) == "○"


def test_machine_char_in_square_set_without_circle():
    c = _cell(char="日", cands=[["日", 0.9], ["曰", 0.8]])
    assert classify(c, Context()) is R.SYMBOL_CELL
    assert detail_of(R.SYMBOL_CELL, c) == "日"


def test_with_ref_stays_seg_defect_when_frag_unrelated():
    # 整理本这位有字：不是符号格
    c = _cell(ref="口", frag=True)
    assert classify(c, Context()) is not R.SYMBOL_CELL


def test_explicit_seg_defect_mark_wins():
    c = _cell(cls="seg_defect")
    assert classify(c, Context()) is R.SEG_DEFECT


def test_plain_frag_without_symbol_still_clipped():
    c = _cell(char="人", cands=[["人", 0.9], ["入", 0.8]])
    assert classify(c, Context()) is R.SEG_DEFECT
