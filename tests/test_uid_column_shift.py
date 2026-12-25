"""换页图左右挪约一列宽：不平移也能配上一半多，护栏不能放过（12-25，后汉书换图页 u 绑到邻格）。"""
import random

import pytest

from guji_manager.uid import booktext as BT
from guji_manager.uid.match import Cell
from guji_manager.uid.shift import suspect_shift


def page(n_cols=8, n_rows=20, pitch=200, w=190, h=110, blank_every=None, seed=1):
    rnd = random.Random(seed)
    out = []
    for c in range(n_cols):
        for r in range(n_rows):
            x = 1600 - c * pitch + rnd.randint(-4, 4)
            y = 60 + r * 120 + rnd.randint(-4, 4)
            out.append(Cell(f"28:115:{c + 1}:{r + 1}", (x, y, x + w, y + h), chr(0x4E00 + c * n_rows + r)))
    return out


def move(cells, dx, dy=0):
    return [Cell(c.id, (c.box[0] + dx, c.box[1] + dy, c.box[2] + dx, c.box[3] + dy), c.c) for c in cells]


@pytest.mark.parametrize("n_cols", [2, 3, 8])
@pytest.mark.parametrize("dx", [190, 200, 210, -200])
def test_one_column_shift_is_caught(n_cols, dx):
    old = page(n_cols=n_cols)
    est = suspect_shift(old, move(old, dx))
    assert est is not None and abs(est[0] - dx) <= 8


def test_same_image_passes():
    old = page()
    assert suspect_shift(old, move(old, 3, -2)) is None
    # 同一页图重切：少数格框变了，不算平移
    new = [c for i, c in enumerate(old) if i % 4] + move(old[::4], 0, 40)
    assert suspect_shift(old, new) is None


class Cut:
    def __init__(self, cells):
        self.page, self.cells = 115, cells


def state(cells):
    st = BT.BookTextState(path="x")
    st.cells[115] = [(100 + i, c.box, c.c) for i, c in enumerate(cells)]
    return st


def line(cells):
    return {"book": "28", "page": 115, "map": {c.id: 900 + i for i, c in enumerate(cells)},
            "lineage": [{"u": 900 + i, "new": True} for i in range(len(cells))]}


def test_adopt_same_image():
    old = page()
    ln = line(old)
    assert BT.adopt(ln, Cut(old), state(old), set()) == len(old)


def test_adopt_refuses_shifted_image():
    old = page()
    new = move(old, 200)
    with pytest.raises(SystemExit, match="整页平移"):
        BT.adopt(line(new), Cut(new), state(old), set())


def test_adopt_refuses_wrong_chars(monkeypatch):
    old = page()
    new = [Cell(c.id, c.box, chr(0x5E00 + i)) for i, c in enumerate(old)]      # 框没动、字全不对
    with pytest.raises(SystemExit, match="对不上"):
        BT.adopt(line(new), Cut(new), state(old), set())
    monkeypatch.setenv("GUJI_UID_CHAR_OK", "115")
    monkeypatch.setenv("GUJI_UID_CHAR_WHY", "核过图")
    assert BT.adopt(line(new), Cut(new), state(old), set()) == len(old)
