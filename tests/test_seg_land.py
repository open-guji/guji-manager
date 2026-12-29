"""网站「调整切分」票（seg/1，12-29）：形状校验、事件 payload.seg、页坐标 → 列图反解、套进整列草稿。"""
import pytest

from guji_manager import land_web as L
from guji_manager import seg_land as S

MEM = "M2X7Q9KA"


def _seg(**kw):
    s = {"v": 1, "mode": "simple", "space": "page_px@top-left", "wh": [1000, 2000], "from": "box",
         "orig": {"top": [[100, 200], [160, 200]], "bottom": [[100, 300], [160, 300]]},
         "top": [[100, 190], [130, 196.5], [160, 190]], "bottom": [[100, 305], [160, 305]]}
    s.update(kw)
    return s


def _v(**kw):
    v = {"item": "pi_1", "ver": 3, "choice": "char", "char": "天", "voter": MEM, "u": 19, "a": "2:2:8", "vol": "001",
         "_vol": "1", "ts": 1796435026127}
    v.update(kw)
    return v


def test_shape_error():
    assert S.seg_shape_error(_seg()) is None
    assert "seg/1" in S.seg_shape_error({**_seg(), "v": 2})
    assert "坐标系" in S.seg_shape_error(_seg(space="raw"))
    assert "从左到右" in S.seg_shape_error(_seg(top=[[100, 190], [100.5, 190], [160, 190]]))
    assert "出了页面" in S.seg_shape_error(_seg(bottom=[[100, 305], [1600, 305]]))
    assert "太近" in S.seg_shape_error(_seg(bottom=[[100, 192], [160, 192]]))
    assert "点数" in S.seg_shape_error(_seg(top=[[100 + i, 190] for i in range(30)]))


def test_event_payload_carries_seg():
    (e,) = L.event_rows([_v(seg=_seg(junk=1))], "b", "r", "t")
    sg = e["payload"]["seg"]
    assert sg["top"] == _seg()["top"] and "junk" not in sg
    (e,) = L.event_rows([_v()], "b", "r", "t")
    assert "seg" not in e["payload"]
    (e,) = L.event_rows([_v(seg={**_seg(), "top": [[1, 1]]})], "b", "r", "t")      # 形状坏：不记
    assert "seg" not in e["payload"]


def test_seg_not_copied_to_extra_confirm():
    base = {"v": "seg_defect", "seg": _seg(), "level": "human"}
    v = _v(choice="cut", pick_src="cand", char="天", voter=MEM)
    cp = L.seg_char_confirm_payload(v, base)
    assert cp is None or "seg" not in cp


def test_sha_state():
    assert S.sha_state({"cells_sha": "abc+def"}, "abc+def") == "same"
    assert S.sha_state({"cells_sha": "abc+def@alt1"}, "abc+def") == "same"
    assert S.sha_state({"cells_sha": "abc+def"}, "xyz+def") == "stale"
    assert S.sha_state({}, "abc") == "unknown" and S.sha_state({"cells_sha": "a"}, None) == "unknown"


def test_page_to_col_roundtrip_real_mapper():
    from guji_manager._cv import ColumnMapper
    from open_guji_cv.seg.frame_types import VLine
    left, right = VLine(x_at_top=300.0, slope=0.01), VLine(x_at_top=460.0, slope=0.004)
    m = ColumnMapper(900, left, right, 100.0, 1000.0)
    for (x, y) in [(10.0, 50.0), (80.0, 400.0), (150.0, 880.0)]:
        X, Y = m.to_page_tr(x, y)
        got = S.page_to_col(m, 900, 899 - X, Y, (75.0, 450.0))
        assert got is not None and abs(got[0] - x) < 0.1 and abs(got[1] - y) < 0.1


def test_seg_to_col_mean_edges():
    class Id:                       # 列图＝页（右上原点）：x_tl = (W-1) - x
        def to_page_tr(self, x, y):
            return (x, y)
    box = S.seg_to_col(_seg(), Id(), 1000, (870.0, 250.0))
    assert box["x0"] == pytest.approx(839.0, abs=0.1) and box["x1"] == pytest.approx(899.0, abs=0.1)
    assert 190 < box["y0"] < 196.5 and box["y1"] == pytest.approx(305.0, abs=0.1)


def test_apply_to_cells_pushes_neighbors_only():
    cells = [{"slot": 1, "sub": None, "kind": "char", "x0": 0, "x1": 60, "y0": 0, "y1": 100},
             {"slot": 2, "sub": None, "kind": "char", "x0": 0, "x1": 60, "y0": 100, "y1": 200},
             {"slot": 3, "sub": None, "kind": "char", "x0": 0, "x1": 60, "y0": 200, "y1": 300},
             {"slot": 4, "sub": None, "kind": "char", "x0": 0, "x1": 60, "y0": 300, "y1": 400}]
    out, notes = S.apply_to_cells(cells, 2, None, {"x0": 2, "x1": 58, "y0": 90, "y1": 215})
    assert [(c["y0"], c["y1"]) for c in out] == [(0, 90), (90, 215), (215, 300), (300, 400)]
    assert cells[0]["y1"] == 100                    # 原表不动
    assert len(notes) == 3
    with pytest.raises(KeyError):
        S.apply_to_cells(cells, 9, None, {"x0": 0, "x1": 1, "y0": 0, "y1": 1})


def test_apply_to_cells_jiazhu_other_half_untouched():
    cells = [{"slot": 5, "sub": "a", "kind": "jiazhu_a", "x0": 30, "x1": 60, "y0": 0, "y1": 50},
             {"slot": 5, "sub": "b", "kind": "jiazhu_b", "x0": 0, "x1": 30, "y0": 0, "y1": 50},
             {"slot": 6, "sub": "a", "kind": "jiazhu_a", "x0": 30, "x1": 60, "y0": 50, "y1": 100},
             {"slot": 6, "sub": "b", "kind": "jiazhu_b", "x0": 0, "x1": 30, "y0": 50, "y1": 100}]
    out, _ = S.apply_to_cells(cells, 5, "a", {"x0": 30, "x1": 60, "y0": 0, "y1": 60})
    by = {(c["slot"], c["sub"]): (c["y0"], c["y1"]) for c in out}
    assert by[(5, "a")] == (0, 60) and by[(6, "a")] == (60, 100)
    assert by[(5, "b")] == (0, 50) and by[(6, "b")] == (50, 100)


def test_vote_vol_raw_ballot_uses_vol_not_site_book_id(tmp_path):
    from guji_manager.seg_land import vote_vol
    (tmp_path / "02").mkdir()
    assert vote_vol({"_vol": "7", "vol": "02", "book": "988g"}, tmp_path) == "7"
    assert vote_vol({"vol": "02", "book": "988g"}, tmp_path) == "02"
    assert vote_vol({"book": "b"}, tmp_path) == "b"
