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
    assert classify(_cell(doubts=["lib_miss"]), Context()) is R.STAGE_MISSING                      # 刻例数不知道：不说库缺字（12-10），是管线缺件（12-11 C01）


def test_evict_review_counts_unless_verified():
    c = _cell(doubts=[EVICT_REVIEW])
    assert classify(c, Context()) is R.EVICT_RECHECK and detail_of(R.EVICT_RECHECK, c) == EVICT_REVIEW   # 12-11 拆出 X06
    v = _cell(doubts=[EVICT_REVIEW], evict_verified=True)
    assert classify(v, Context()) not in (R.SEG_DEFECT, R.EVICT_RECHECK)


def test_verified_file(tmp_path):
    (tmp_path / "seg-verified.txt").write_text("# 切分线核无误\n17:3:5  # 注\n\n18:1:1\n", encoding="utf-8")
    assert _verified_cells(tmp_path) == {"17:3:5", "18:1:1"}
    assert _verified_cells(tmp_path / "nope") == set()


def _strong(**kw):
    return _cell(cands=[["人", 0.97], ["入", 0.8]], **kw)


def test_strong_agree_not_seg_defect():
    """机器字＝参校字＝库首位且分 ≥0.95：并格嫌疑（扁字 一／入／八）与闸降级的 seg_defect 疑问码不再归切分（12-11，w24 061–072 读回）。"""
    assert classify(_strong(wide=True), Context()) is not R.SEG_DEFECT
    assert classify(_strong(doubts=["seg_defect"]), Context()) is not R.SEG_DEFECT
    # 分不够高、或机器≠参校：照旧归 S04
    assert classify(_cell(wide=True), Context()) is R.SEG_DEFECT
    assert classify(_cell(wide=True, cands=[["人", 0.8]]), Context()) is R.SEG_DEFECT
    assert classify(_cell(doubts=["seg_defect"]), Context()) is R.SEG_DEFECT
    # 12-15：机器字＝库首位且≥0.95 时宽高比不算并格证据（旦/且、之 这类扁字，参校不同也不归切分）
    assert classify(_strong(ref="入", wide=True), Context()) is not R.SEG_DEFECT
    assert classify(_strong(doubts=["seg_defect"], ref="入"), Context()) is R.SEG_DEFECT
    # 人标切坏、自检标的格不豁免
    assert classify(_strong(cls="seg_defect"), Context()) is R.SEG_DEFECT


def test_stage_missing_detail_and_read_broken_goes_p01():
    ctx = Context(lib_own=lambda ch: 5)                 # 库接了，本书 5 例
    c = _cell(char="希", ref="并", doubts=["lib_miss", "replace_align"], cands=[["希", 0.8]])
    assert classify(c, ctx) is R.REF_OCR_DIFF          # 读坏格：机器读成别的字，归 P01 不归库
    assert classify(_cell(doubts=["lib_miss"]), ctx) is R.LIB_UNRECOGNIZED   # 机器＝参校的印糊整字仍是 L04 lib_diff
    d = _cell(doubts=["lib_miss"])
    assert classify(d, Context()) is R.STAGE_MISSING and detail_of(R.STAGE_MISSING, d) == "glyph_db:人"


def test_wide_ids_filters_flat_and_too_wide(tmp_path):
    import json
    from guji_manager.review.reasons import _wide_ids
    d = tmp_path / "cell_shrink"; d.mkdir()
    chars = [{"id": f"b:1:1:{i}", "width": 100, "height": 100} for i in range(6)]
    chars += [{"id": "b:1:2:1", "width": 180, "height": 100},    # 并格：宽高比 1.8、框高同本页
              {"id": "b:1:2:2", "width": 180, "height": 40},     # 扁字「一」：框高 <0.7 中位数
              {"id": "b:1:2:3", "width": 400, "height": 100}]    # 宽高比 >3：不是两字并格
    (d / "p0001.json").write_text(json.dumps({"char_index": {"columns": [{"chars": chars}]}}), encoding="utf-8")
    assert _wide_ids(tmp_path, "p0001.json") == {"b:1:2:1"}


def test_ref_ocr_diff_kinds():
    from guji_manager.review.reasons import build_context
    a = _cell(id="v:1:2:3", char="入", ref="人", ref_op="replace", cands=[["入", 0.8]])
    b = _cell(id="v:1:2:4", char="大", ref="天", ref_op="replace", cands=[["大", 0.8]])
    z = _cell(id="v:1:5:9", char="未", ref="末", ref_op="replace", cands=[["未", 0.8]])
    x = build_context([a, b, z])
    from guji_manager.review.reasons import kind_of
    assert detail_of(R.REF_OCR_DIFF, a, x) == "人>入"                   # detail 不变
    assert kind_of(R.REF_OCR_DIFF, a, x) == "shift"                  # 同列相邻行连着不一致
    assert kind_of(R.REF_OCR_DIFF, z, x) in ("near", "other")
    assert kind_of(R.REF_FINAL_DIFF, z, x) == ""
    n = _cell(id="v:1:6:1", char=None, ref="人", ref_op="replace", cands=[])
    assert kind_of(R.REF_OCR_DIFF, n, x) == "no_top"


def test_lib_missing_folds_codepoint_variant():
    """脉经 12-11：参校字 黄 本书 0 例但异码位 黃 160 例 → 不归 L01。"""
    from guji_manager.review.reasons import build_context
    av = lambda a, b: {a, b} == {"黄", "黃"}                       # noqa: E731
    own = {"黄": 0, "黃": 160, "闕": 0}
    x = build_context([], lib_own=lambda ch: own.get(ch, 0), are_variants=av)
    c = _cell(char="黃", ref="黄", ref_op="replace", cands=[["黃", 0.8]], doubts=["lib_miss"])
    r = classify(c, x)
    assert r is not R.LIB_MISSING and r is not R.LIB_SPARSE_DISSENT and detail_of(R.REF_OCR_DIFF, c, x) == "黄>黃"
    from guji_manager.review.reasons import kind_of
    assert kind_of(R.REF_OCR_DIFF, c, x) == "codepoint"
    z = _cell(char="闕", ref="闕", cands=[["闕", 0.8]], doubts=["lib_miss"])
    assert classify(z, x) is R.LIB_MISSING                        # 真 0 例、无等价字：照旧 L01


def test_verified_column_suppresses_machine_seg_defect(tmp_path):
    """12-14：AI 级旗列全看判切线对的列，写 `页:列` 整列行；机器判的 wide／seg_defect 码不再归切分，人裁来源（cls）不受影响。"""
    (tmp_path / "seg-verified.txt").write_text("17:3  # 整列\n", encoding="utf-8")
    assert _verified_cells(tmp_path) == {"17:3"}
    assert classify(_cell(wide=True), Context()) is R.SEG_DEFECT
    assert classify(_cell(wide=True, cands=[["人", 0.8]]), Context()) is R.SEG_DEFECT
    assert classify(_cell(wide=True, evict_verified=True), Context()) is not R.SEG_DEFECT
    assert classify(_cell(doubts=["seg_defect"], evict_verified=True), Context()) is not R.SEG_DEFECT
    assert classify(_cell(cls="seg_defect", evict_verified=True), Context()) is R.SEG_DEFECT


def test_verified_cells_not_unaligned():
    """12-15：切分线核过框无误的列，整页/整列对不上不再归 S01/S02（真因是整理本缺这半叶，落到参校类）。"""
    from guji_manager.review.reasons import _col, _page
    ctx = Context()
    c = _cell(ref="")
    ctx.col_noref[_col(c.id)] = 9
    ctx.page_noref[_page(c.id)] = 20
    assert classify(c, ctx) in (R.SEG_PAGE_UNALIGNED, R.SEG_COL_UNALIGNED)
    cv = _cell(ref="", evict_verified=True)
    assert classify(cv, ctx) not in (R.SEG_PAGE_UNALIGNED, R.SEG_COL_UNALIGNED)
