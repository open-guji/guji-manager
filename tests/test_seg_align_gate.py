from guji_manager import seg_align_gate as ag
from guji_manager.review.reasons import Cell


def _page(n_noref=10, good=True, page=5):
    cells = {}
    for i in range(1, n_noref + 1):
        cid = f"01:{page}:{(i - 1) // 5 + 1}:{i}"
        cells[f"{page}:{(i - 1) // 5 + 1}:{i}"] = Cell(id=cid, char="字", ref=None, cands=[["字" if good else "它", 0.97 if good else 0.7]])
    return cells


def test_page_without_ref_but_good_cut_is_not_suspect():
    rows = ag.evaluate(_page(good=True))
    assert rows and all(r["verdict"] == "对位缺·切分无恙" for r in rows)


def test_page_with_weak_evidence_is_suspect():
    rows = ag.evaluate(_page(good=False))
    assert rows and any(r["verdict"] == "疑切分" for r in rows)


def test_frag_cell_is_not_ok():
    c = Cell(id="01:5:1:1", char="字", cands=[["字", 0.99]], frag=True)
    assert not ag.cell_ok(c)
