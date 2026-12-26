"""cv align_ref gap_hint 命中的格（cell_ref_kind=gap）：参校有字、没对进链，不报整页／整列没对上（S01／S02），落 R02；夹注段、有切分疑问的列仍 S01。"""
from guji_manager.alt_cut import align_for_seed
from guji_manager.review.reasons import Cell, R, _gap_ok_ids, build_context, classify


def _cells(n=12, gap=True):
    return [Cell(id=f"书:3:{1 + i // 6}:{i % 6 + 1}", char="人", ref=None, gap_fill=gap) for i in range(n)]


def test_gap_fill_cells_are_ref_gap_not_s01_s02():
    cs = _cells()
    x = build_context(cs)
    assert {classify(c, x) for c in cs} == {R.REF_GAP}


def test_same_cells_without_gap_fill_stay_s01():
    cs = _cells(gap=False)
    assert classify(cs[0], build_context(cs)) == R.SEG_PAGE_UNALIGNED


def _col(spec):
    """spec: [(格号末段, 额外字段)] → 一列。"""
    return {"chars": [{"id": f"书:3:1:{t}", "slot": int("".join(c for c in t if c.isdigit())), **kw} for t, kw in spec]}


def test_gap_ok_ids_body_cells_in_clean_column():
    col = _col([("1", {}), ("2", {}), ("3", {})])
    assert _gap_ok_ids(col, {"书:3:1:2", "书:3:1:3"}, set(), set(), set()) == {"书:3:1:2", "书:3:1:3"}


def test_gap_ok_ids_rejects_jiazhu_and_neighbours():
    col = _col([("1", {}), ("2", {}), ("3", {}), ("4a", {}), ("5", {})])
    g = {f"书:3:1:{t}" for t in ("1", "2", "3", "4a", "5")}
    # 夹注半格本身、紧邻夹注的格不认；隔一格的认
    assert _gap_ok_ids(col, g, set(), set(), set()) == {"书:3:1:1", "书:3:1:2"}


def test_gap_ok_ids_rejects_shape_flags_near_and_column_seg_signals():
    col = _col([("1", {}), ("2", {}), ("3", {}), ("4", {})])
    g = {"书:3:1:1", "书:3:1:2", "书:3:1:3", "书:3:1:4"}
    assert _gap_ok_ids(col, g, {"书:3:1:3"}, set(), set()) == {"书:3:1:1"}            # 半截格：它和左右邻都不认
    bad = _col([("1", {"doubts": ["seg_defect"]}), ("2", {}), ("3", {})])
    assert _gap_ok_ids(bad, g, set(), set(), set()) == set()                          # 本列有切分疑问：整列不认
    bad2 = _col([("1", {}), ("2", {"evidence": {"seg_kind": "jiazhu_uneven"}})])
    assert _gap_ok_ids(bad2, g, set(), set(), set()) == set()


def test_alt_columns_drop_gap_kinds():
    al = {"alt_cols": [2], "alt_draft": {"coord": [{"id": "书:3:2:1", "ref_char": "人"}]}, "chars": [], "coord": [],
          "cell_ref_kind": {"书:3:1:1": "gap", "书:3:2:1": "gap"}}
    out = align_for_seed({"alt_cols": [2]}, al)
    assert out["cell_ref_kind"] == {"书:3:1:1": "gap"}


def test_near_agree_conflict_code_lands_on_near_form_guard():
    """cv seed_admit.near_agree_veto（12-22）退回待审的格带疑问码 near_agree_conflict → 形近护栏 R.NEAR_FORM_GUARD，不落 unknown。"""
    c = Cell(id="书:3:1:7", char="土", ref="土", doubts=["near_agree_conflict"])
    assert classify(c, build_context([c])) == R.NEAR_FORM_GUARD


def test_ctx_oppose_code_lands_on_near_form_guard():
    """cv admit_risks.ctx_oppose_pass（语料上下文强烈反对放行字）退回的格带疑问码 ctx_oppose → 形近护栏，不落 unknown。"""
    c = Cell(id="书:3:1:7", char="予", ref="予", doubts=["ctx_oppose"])
    assert classify(c, build_context([c])) == R.NEAR_FORM_GUARD
