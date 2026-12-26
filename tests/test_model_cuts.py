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


def test_right_only_run_becomes_solo_but_pair_tail_stays_a():
    """左边没字的一段＝單行小注（整格号、sub 空，框取右半）；双行小注末行缺左格的照旧是 a。"""
    cells = mc.to_cells([["char", 100, 200], ["a", 200, 290], ["a", 290, 380]], _mapper(), CX, gap_x=52.0)
    assert [(c["slot"], c["sub"], c["kind"], c["x0"]) for c in cells] == [
        (1, None, "char", 4.0), (2, None, "jiazhu_solo", 52.0), (3, None, "jiazhu_solo", 52.0)]
    cells = mc.to_cells([["a", 100, 190], ["b", 100, 190], ["a", 190, 280]], _mapper(), CX, gap_x=52.0)
    assert [(c["slot"], c["kind"]) for c in cells] == [(1, "jiazhu_a"), (2, "jiazhu_a"), (1, "jiazhu_b")]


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


@pytest.mark.parametrize("model,ws,vol,page,stop", [
    ("g5", "988g25ri0x", "05", 213, True),
    ("g5.pt", "988g25ri0x", "5", 225, True),
    ("colnet-g5", "988g25ri0x", "05", 220, True),
    ("g4", "988g25ri0x", "05", 220, False),
    ("g51", "988g25ri0x", "05", 220, False),
    ("g5", "988g25ri0x", "05", 212, False),
    ("g5", "988g25ri0x", "05", 226, False),
    ("g5", "988g44mdch", "05", 220, False),
    ("g4", "99k3i35yww", "3", 21, False),
])
def test_某版模型不许用的页(model, ws, vol, page, stop):
    if stop:
        with pytest.raises(mc.CutsError, match="第四版"):
            mc.check_model_page(model, ws, vol, page)
    else:
        mc.check_model_page(model, ws, vol, page)


@pytest.mark.parametrize("vol", ["1", "03", "6"])
def test_脉经整部不用第五版切线(vol):
    with pytest.raises(mc.CutsError, match="脉经"):
        mc.check_model_page("g5", "99k3i35yww", vol, 21)


def test_单行小注与整字略叠在正中分开_叠多了不转():
    cells = mc.to_cells([["char", 100, 200], ["a", 190, 290], ["char", 286, 386]], _mapper(), CX, gap_x=52.0)
    ys = [(c["y0"], c["y1"]) for c in cells]
    assert ys[0][1] == ys[1][0] == pytest.approx(145, abs=0.2) and ys[1][1] == ys[2][0]
    assert [c["slot"] for c in cells] == [1, 2, 3]
    with pytest.raises(mc.CutsError, match="叠住"):
        mc.to_cells([["char", 100, 200], ["a", 160, 260]], _mapper(), CX, gap_x=52.0)


def test_单行小注的写法跟现行产物走():
    cuts = [["char", 100, 200], ["a", 200, 290], ["a", 290, 380]]
    m = _mapper()
    ys = [(c["y0"], c["y1"]) for c in mc.to_cells(cuts, m, CX, gap_x=52.0)]
    cur = [dict(slot=i + 1, sub=s, kind=k, y0=y[0] + 5, y1=y[1] + 5)
           for i, (y, s, k) in enumerate(zip(ys, (None, "a", None), ("char", "jiazhu_a", "char")))]
    cur.append(dict(slot=2, sub="b", kind="jiazhu_b", y0=ys[2][0], y1=ys[2][1]))
    cells = mc.to_cells(cuts, m, CX, gap_x=52.0, cur=cur)
    assert [(c["slot"], c["sub"], c["kind"]) for c in cells] == [
        (1, None, "char"), (2, "a", "jiazhu_a"), (3, None, "jiazhu_solo")]


def test_model_capabilities_cover_registered_versions():
    from guji_manager.colnet import WEIGHTS

    caps = mc.MODEL_CAPABILITIES
    assert set(caps) == set(WEIGHTS) == {"g4", "g5", "g6", "g6b"}
    assert [k for k, v in caps.items() if v["default"]] == ["g5"]
    assert caps["g6"]["metrics"]["regular_exact"] == 2342
    assert caps["g6"]["metrics"]["hard"] == 872
    assert caps["g6"]["metrics"]["hard_supp"] == 27
    assert caps["g6"]["metrics"]["merge_yi_seal"] == 279
    assert caps["g6b"]["metrics"]["hard_supp"] == 29
    assert caps["g6b"]["metrics"]["merge_yi_seal"] == 290
    assert caps["g6b"]["metrics"]["regular_exact"] == 2312
    assert ("g5", "988g25ri0x", "05") in mc.NOT_FOR
    assert all(("g5", "99k3i35yww", f"{v:02d}") in mc.NOT_FOR for v in range(1, 7))
