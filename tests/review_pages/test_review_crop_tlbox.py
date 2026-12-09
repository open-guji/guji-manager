"""人审页取图走 cv 取图入口 `cell_image.to_tl_box`（CV0 12-02 群发）：右上原点框 x→W−1−x，W 取所裁图自己的宽。"""
import builtins

import numpy as np
import pytest

from guji_manager.review_pages import crop


def test_tl_box_mirrors_x():
    # 页宽 200，右上原点 [160,·,179,·] ＝ 左上原点 x∈[20,40)
    assert crop.tl_box([160, 5, 179, 30], 200) == (20, 5, 40, 31)
    assert crop.to_image_box([160, 5, 179, 30], 200, pad=2) == (18, 3, 42, 33)
    assert crop.to_image_box([0, 0, 5, 5], 200, pad=10)[2] == 200        # 右缘夹在图内


def test_tl_box_matches_cv_entry():
    cv = pytest.importorskip("guji_manager.review_pages.cell_image")
    for b in ([160, 5, 179, 30], [10.4, 2.6, 33.5, 40.2], [0, 0, 199, 99]):
        assert crop.tl_box(b, 200) == tuple(cv.to_tl_box(b, 200))


def test_tl_box_fallback_same_as_cv(monkeypatch):
    """cv 还没有 cell_image 时本地兜底同口径。"""
    real = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):
        if fromlist and "to_tl_box" in fromlist:
            raise ImportError("old cv")
        return real(name, globals, locals, fromlist, level)

    want = [crop.tl_box(b, 200) for b in ([160, 5, 179, 30], [10.4, 2.6, 33.5, 40.2])]
    monkeypatch.setattr(builtins, "__import__", fake)
    assert [crop.tl_box(b, 200) for b in ([160, 5, 179, 30], [10.4, 2.6, 33.5, 40.2])] == want


def test_crop_asymmetric_page_hits_right_cell():
    """不对称合成页：左侧格全黑、镜像位置全白；按右上原点框裁到的必须是黑块。"""
    from PIL import Image
    a = np.full((50, 200), 255, np.uint8)
    a[5:31, 20:40] = 0
    im = Image.fromarray(a)
    got = np.asarray(im.crop(crop.to_image_box([160, 5, 179, 30], im.width)))
    assert got.max() == 0
