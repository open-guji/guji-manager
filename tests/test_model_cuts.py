"""模型切线 → 整列格表（model_cuts）：坐标换算、夹注配对、配不上不转。"""
from __future__ import annotations

import pytest

from guji_manager import model_cuts as mc
from guji_manager._cv import ColumnMapper, geom_vline

CX = (4.0, 96.0)


def _mapper(slope=0.0):
    def v(x):
        return geom_vline([x, slope, None, None, None, None])
    return ColumnMapper(1000, v(300.0), v(200.0), 50.0, 1050.0)


def _page_ys(m, ys, x):
    return [m.to_page_tl(x, y)[1] for y in ys]


@pytest.mark.parametrize("slope", [0.0, 0.03])
def test_chars_round_trip_on_skewed_column(slope):
    m = _mapper(slope)
    want = [100, 200, 320, 400]
    p = _page_ys(m, want, sum(CX) / 2)
    cells = mc.to_cells([["char", a, b] for a, b in zip(p, p[1:])], m, CX)
    assert [c["slot"] for c in cells] == [1, 2, 3]
    assert [c["y0"] for c in cells] + [cells[-1]["y1"]] == pytest.approx(want, abs=0.2)
    assert {(c["x0"], c["x1"]) for c in cells} == {CX}


def test_note_pairs_share_slot_and_following_char_continues():
    cuts = [["char", 100, 200], ["a", 200, 250], ["b", 202, 251], ["a", 250, 300], ["char", 300, 400]]
    cells = mc.to_cells(cuts, _mapper(), CX, gap_x=52.0)
    assert [(c["slot"], c["sub"]) for c in cells] == [(1, None), (2, "a"), (3, "a"), (2, "b"), (4, None)]
    a, b = cells[1], cells[3]
    assert (a["x0"], a["x1"], b["x0"], b["x1"]) == (52.0, 96.0, 4.0, 52.0)


@pytest.mark.parametrize("cuts, why", [
    ([["a", 100, 150], ["a", 150, 200], ["b", 100, 150], ["b", 150, 200], ["b", 200, 250]], "配不上"),
    ([["a", 100, 150], ["a", 150, 200], ["a", 200, 250], ["b", 100, 150]], "配不上"),
    ([["a", 100, 150], ["a", 150, 200], ["b", 150, 200]], "错开"),
    ([["char", 100, 200], ["char", 150, 260]], "叠住"),
    ([["char", 900, 1000], ["char", 1100, 1200]], "列图外"),
    ([], "没有切线"),
])
def test_refuses_instead_of_guessing(cuts, why):
    with pytest.raises(mc.CutsError, match=why):
        mc.to_cells(cuts, _mapper(), CX)


def test_end_cells_are_clipped_to_column_image():
    cells = mc.to_cells([["char", 30, 130], ["char", 130, 230]], _mapper(), CX)
    assert cells[0]["y0"] == 0.0 and cells[0]["y1"] > 0


def test_model_pin_is_recognisable():
    assert mc.is_model_pin({"status": "active", "input": {"cut_source": {"kind": "model"}}})
    assert not mc.is_model_pin({"status": "active", "input": {}})
    assert not mc.is_model_pin({"status": "retired", "input": {"cut_source": {"kind": "model"}}})
