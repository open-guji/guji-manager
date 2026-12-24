from guji_manager import seg_align_gate as ag
from guji_manager.review.reasons import Cell


def _page(n_noref=10, good=True, page=5):
    cells = {}
    for i in range(1, n_noref + 1):
        cid = f"01:{page}:{(i - 1) // 5 + 1}:{i}"
        cells[f"{page}:{(i - 1) // 5 + 1}:{i}"] = Cell(id=cid, char="字", ref=None, cands=[["字" if good else "它", 0.97 if good else 0.7]])
    return cells


def test_page_without_ref_but_good_cut_is_not_suspect():
    rows = ag.evaluate(_page(good=True), legacy=True)
    assert rows and all(r["verdict"] == "对位缺·切分无恙" for r in rows)


def test_page_with_weak_evidence_is_suspect():
    rows = ag.evaluate(_page(good=False), legacy=True)
    assert rows and any(r["verdict"] == "疑切分" for r in rows)


def test_frag_cell_is_not_ok():
    c = Cell(id="01:5:1:1", char="字", cands=[["字", 0.99]], frag=True)
    assert not ag.cell_ok(c)


def test_blank_tail_seats_are_not_suspect():
    cells = {}
    for i in range(1, 13):
        cells[f"39:7:{i}"] = Cell(id=f"51:39:7:{i}", char="𭽖", cands=[["𭽖", 0.42]], doubts=["context_blank_cell"])
    rows = ag.evaluate(cells)
    assert rows and all(r["verdict"] == "空位格·非切分" for r in rows)


def test_run_counts_cells_read_and_zero_is_visible(tmp_path):
    read = {}
    assert ag.run(["99"], tmp_path, read=read) == [] and read == {"99": 0}   # 读空：调用方据此拒绝「0 命中＝过」


def test_new_rule_bad_reading_but_good_cut_is_not_suspect():
    """读字乱、切分旗全无、列格数一致 → 未对位·待审（不挡）。"""
    rows = ag.evaluate(_page(good=False), col_sizes={"01:5:1": 5, "01:5:2": 5})
    assert rows and all(r["verdict"] == "未对位·待审" for r in rows)


def test_new_rule_seg_flags_are_suspect():
    cells = _page(good=True)
    for c in list(cells.values())[:3]:
        c.frag = True
    rows = ag.evaluate(cells)
    assert any(r["verdict"] == "疑切分" for r in rows)


def test_new_rule_column_size_mismatch_alone_is_not_suspect():
    """标题列、夹注列、末列合法短：列格数不符单独不报（CV4 12-24 p77／p44）。"""
    rows = ag.evaluate(_page(good=False), col_sizes={"01:5:1": 5, "01:5:2": 4, "01:6:1": 5, "01:6:2": 5, "01:7:1": 5})
    assert rows and all(r["verdict"] == "未对位·待审" for r in rows)


def test_new_rule_column_size_mismatch_with_seg_flag_is_suspect():
    """格数不符且该列有框与字不吻合的旗（bleed 含边线等）→ 疑切分（p45 第 1 列版心当正文）。"""
    cells = _page(good=False)
    cells["5:2:6"].bleed = True
    rows = ag.evaluate(cells, col_sizes={"01:5:1": 5, "01:5:2": 4, "01:6:1": 5, "01:6:2": 5, "01:7:1": 5})
    assert any(r["verdict"] == "疑切分" for r in rows)
