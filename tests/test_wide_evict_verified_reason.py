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
    assert classify(_cell(doubts=["seg_defect"]), Context()) is R.SEG_DEFECT
    assert classify(_strong(ref="入", wide=True), Context()) is R.SEG_DEFECT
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


def test_stage_missing_ref_corpus():
    c = _cell(ref=None, ref_by_design=True, ref_unreadable=True)
    assert classify(c, Context()) is R.STAGE_MISSING and detail_of(R.STAGE_MISSING, c) == "ref_corpus"
    d = _cell(ref=None, ref_by_design=True)                  # 声明无参照：照旧 R04
    assert classify(d, Context()) is R.REF_NONE_SOLO


def test_ref_ocr_diff_kinds():
    from guji_manager.review.reasons import build_context
    a = _cell(id="v:1:2:3", char="入", ref="人", ref_op="replace", cands=[["入", 0.8]])
    b = _cell(id="v:1:2:4", char="大", ref="天", ref_op="replace", cands=[["大", 0.8]])
    z = _cell(id="v:1:5:9", char="未", ref="末", ref_op="replace", cands=[["未", 0.8]])
    x = build_context([a, b, z])
    assert detail_of(R.REF_OCR_DIFF, a, x) == "shift:人>入"           # 同列相邻行连着不一致
    assert detail_of(R.REF_OCR_DIFF, z, x).split(":")[0] in ("near", "other")
    n = _cell(id="v:1:6:1", char=None, ref="人", ref_op="replace", cands=[])
    assert detail_of(R.REF_OCR_DIFF, n, x).startswith("no_top:")
