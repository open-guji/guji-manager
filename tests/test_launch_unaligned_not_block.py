"""首发判停：参校本未对齐（seg_*_unaligned）只算待审、不挡首发；真切分错（seg_defect 等）照挡（用户 12-24 13:45 PST）。"""
from types import SimpleNamespace as NS


class R(str):
    value = property(lambda self: str(self))

from guji_manager.launch import v01
from guji_manager.review import reasons as RS


def _run(monkeypatch, tmp_path, reasons):
    cells = {f"{i}:1:1": NS(doubts=[], char="x", ref="y") for i, _ in enumerate(reasons, 1)}
    res = {f"b:{k}": (R(r), "") for k, r in zip(cells, reasons)}
    monkeypatch.setattr(RS, "book_cells", lambda p, b: cells)
    monkeypatch.setattr(RS, "reasons_for_pending", lambda doc, p, b, glyph_db=None: res)
    monkeypatch.setattr(v01, "lib_count_fn", lambda ws, t: (None, tmp_path))
    monkeypatch.setattr("guji_manager.review.pending_reason.specs", lambda: {})
    return v01.gate(tmp_path, "b", tmp_path, "t", tmp_path / "out")["summary"]


def test_unaligned_only_does_not_block(monkeypatch, tmp_path):
    s = _run(monkeypatch, tmp_path, ["seg_page_unaligned", "seg_col_unaligned", "lib_missing"])
    assert s["algo"] == 0 and s["unaligned"] == 2 and s["n"] == 3     # 算进待审总数，单列条数


def test_real_seg_error_still_blocks(monkeypatch, tmp_path):
    s = _run(monkeypatch, tmp_path, ["seg_page_unaligned", "col_width_out_of_band"])
    assert s["algo"] == 1 and s["unaligned"] == 1
