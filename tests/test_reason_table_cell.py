"""T01 table_unreviewed（GM2 12-22，CV4 问）：表格格（col≥1000000）排在所有原因之前，不借 ref_none_solo／lib_unrecognized。"""
from guji_manager.review import reasons as RS
from guji_manager.review.pending_reason import PendingReason as R, specs


def test_table_cell_first():
    sp = specs()[R.TABLE_UNREVIEWED]
    assert sp.code == "T01" and sp.route.value == "human" and sp.category.value == "table"
    assert min(s.priority for s in specs().values()) == sp.priority       # 排在最前


def test_classify_table_cell_beats_ref_none_solo():
    c = RS.Cell(id="05:1:1010101:1", char="一", ref_by_design=True, table_cell=True)
    assert RS.classify(c, RS.Context()) is R.TABLE_UNREVIEWED
    c2 = RS.Cell(id="05:1:3:1", char="一", ref_by_design=True)
    assert RS.classify(c2, RS.Context()) is not R.TABLE_UNREVIEWED
