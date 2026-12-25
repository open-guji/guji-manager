"""col_ink_check：合成页图（几列黑块当字列）＋格框，检查竖带命中／不命中。"""
import numpy as np

from guji_manager.ops import col_ink_check as C

W, H = 1000, 1400


def _page(cols, frame=True):
    im = np.full((H, W, 3), 255, np.uint8)
    if frame:
        im[:, 40:46] = 0
        im[:, W - 46:W - 40] = 0                              # 外框长竖线
    rng = np.random.default_rng(1)
    for x0 in cols:                                           # 一列字：每 100px 一个 70px 的墨块，宽 90
        for y in range(120, 1300, 100):
            blk = (rng.random((70, 90)) < 0.55)
            im[y:y + 70, x0:x0 + 90][blk] = 0
    return im


def _boxes(cols):
    return [[x0, y, 90, 100] for x0 in cols for y in range(110, 1300, 100)]


def test_missing_column_found():
    cols = [120, 260, 400, 540, 680, 820]
    im = _page(cols)
    r = C.uncovered_stripes(im, _boxes([c for c in cols if c != 400]))
    assert len(r) == 1 and 380 <= r[0][0] <= 420 and r[0][1] <= 520


def test_all_covered_no_hit():
    cols = [120, 260, 400, 540, 680, 820]
    assert C.uncovered_stripes(_page(cols), _boxes(cols)) == []


def test_sparse_page_not_flagged():
    im = np.full((H, W, 3), 255, np.uint8)
    im[:, 40:46] = 0
    im[:, W - 46:W - 40] = 0
    im[600:640, 480:540] = 0                                  # 只有一个字（题名页、卷末页）
    assert C.uncovered_stripes(im, _boxes([120, 260])) == []
