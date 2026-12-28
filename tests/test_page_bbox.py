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
