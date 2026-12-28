"""cell_box_gate.page_bbox：新入库带页图框（GM2 12-28 查出各书 glyph_instances.bbox 几乎全空）。读不到＝None，不抛。"""
import json

from guji_manager import cell_box_gate as g


def test_page_bbox_reads_cell_shrink_and_none_when_missing(tmp_path, monkeypatch):
    prod = tmp_path / "BK" / "cell_shrink"
    prod.mkdir(parents=True)
    (prod / "p0003.json").write_text(json.dumps({"columns": [
        {"col": 2, "chars": [{"slot": 5, "sub": "", "bbox_page": [10, 20, 30, 60]}]}]}), encoding="utf-8")
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "products_root", lambda: tmp_path)
    assert g.page_bbox("BK", "v2:BK:3:2:5") == [10.0, 20.0, 30.0, 60.0]
    assert g.page_bbox("BK", "BK:3:2:6") is None
    assert g.page_bbox("NOBOOK", "NOBOOK:3:2:5") is None


def test_page_bbox_alt_cols_read_alt_columns(tmp_path, monkeypatch):
    """备选切法列（align_ref.alt_cols）的格框读 cell_shrink 的 alt_columns，不读主切 columns（CV0 12-24/12-28）。"""
    b = tmp_path / "BK"
    (b / "cell_shrink").mkdir(parents=True)
    (b / "align_ref").mkdir()
    (b / "cell_shrink" / "p0003.json").write_text(json.dumps({"char_index": {
        "columns": [{"col": 2, "chars": [{"slot": 5, "sub": "", "bbox_page": [1, 1, 2, 2]}]},
                    {"col": 3, "chars": [{"slot": 5, "sub": "", "bbox_page": [7, 7, 8, 8]}]}],
        "alt_columns": [{"col": 2, "alt_id": "a1", "chars": [{"slot": 5, "sub": "", "bbox_page": [10, 20, 30, 60]}]}]}}),
        encoding="utf-8")
    (b / "align_ref" / "p0003.json").write_text(json.dumps({"alt_cols": [2]}), encoding="utf-8")
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "products_root", lambda: tmp_path)
    assert g.page_bbox("BK", "BK:3:2:5") == [10.0, 20.0, 30.0, 60.0]     # 备选列取 alt_columns
    assert g.page_bbox("BK", "BK:3:3:5") == [7.0, 7.0, 8.0, 8.0]         # 其余列取 columns
