"""T27：宽高比>1.6 的并格归 seg_defect/merged；切分线核无误清单里的 evict_review 格不再算 seg_defect。"""
from guji_manager.review.pending_reason import PendingReason as R
from guji_manager.review.reasons import Cell, Context, classify, detail_of, EVICT_REVIEW, _verified_cells


def _cell(**kw):
    base = dict(id="全唐文:17:3:5", char="人", ref="人", cands=[["人", 0.9], ["入", 0.8]])
    base.update(kw)
    return Cell(**base)


def test_wide_cell_is_seg_defect_merged():
    c = _cell(wide=True, doubts=["lib_miss"])        # 以前会落 lib_missing
    assert classify(c, Context()) is R.SEG_DEFECT
    assert detail_of(R.SEG_DEFECT, c) == "merged"


def test_not_wide_unchanged():
    assert classify(_cell(doubts=["lib_miss"]), Context(lib_own=lambda ch: 0)) is R.LIB_MISSING     # 真 0 例才是库缺字
    assert classify(_cell(doubts=["lib_miss"]), Context()) is R.LIB_UNRECOGNIZED                    # 刻例数不知道：不说库缺字（12-10）


def test_evict_review_counts_unless_verified():
    c = _cell(doubts=[EVICT_REVIEW])
    assert classify(c, Context()) is R.SEG_DEFECT and detail_of(R.SEG_DEFECT, c) == EVICT_REVIEW
    v = _cell(doubts=[EVICT_REVIEW], evict_verified=True)
    assert classify(v, Context()) is not R.SEG_DEFECT


def test_verified_file(tmp_path):
    (tmp_path / "seg-verified.txt").write_text("# 切分线核无误\n17:3:5  # 注\n\n18:1:1\n", encoding="utf-8")
    assert _verified_cells(tmp_path) == {"17:3:5", "18:1:1"}
    assert _verified_cells(tmp_path / "nope") == set()
