"""char_review ingest：人裁 confirm 带出页那一版的格框（KX 第 3 册 12-09：只带格号的 479 条重切后全判 unanchored）。"""
from guji_manager import _cv
from guji_manager.review_pages import char_review
from guji_manager.uid import source


def test_review_boxes(monkeypatch):
    monkeypatch.setattr(_cv, "ProductStore", lambda: object(), raising=False)
    monkeypatch.setattr(_cv, "_cells_versions", lambda b, p, s: [("current", 0.0, None, f"cells{p}")], raising=False)
    idx = {(4, 23, "b"): ([1.0, 2.0, 3.0, 4.0], "jiazhu"), (2, 5, ""): ([5.0, 6.0, 7.0, 8.0], "big")}
    monkeypatch.setattr(_cv, "_cell_index", lambda cells: idx if cells == "cells29" else {}, raising=False)
    monkeypatch.setattr(source, "page_cells_sha", lambda b, p, s: "sha")
    boxes, miss = char_review._review_boxes("03", ["03:29:4:23b", "03:29:2:5", "03:30:1:1"])
    assert miss == ["03:30:1:1"]
    assert boxes["03:29:4:23b"] == {"space": "raw_page_px@top-right", "bbox": [1.0, 2.0, 3.0, 4.0],
                                   "source": "char_review", "cells_sha": "sha"}
    assert boxes["03:29:2:5"]["bbox"] == [5.0, 6.0, 7.0, 8.0]
