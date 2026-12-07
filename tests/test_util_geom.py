import pytest

from guji_manager.util.geom import iou_xywh, iou_xyxy


def test_iou_xyxy():
    assert iou_xyxy((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou_xyxy((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(50 / 150)
    assert iou_xyxy((0, 0, 10, 10), (10, 0, 20, 10)) == 0.0          # 只挨着
    # #2074 的例子：上下相邻两格，交并比是 0（拿 xywh 口径算会是 0.847）
    assert iou_xyxy((1800, 1000, 1850, 1060), (1800, 1060, 1850, 1120)) == 0.0


def test_iou_xywh():
    assert iou_xywh((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou_xywh((0, 0, 10, 10), (5, 0, 10, 10)) == pytest.approx(50 / 150)
    assert iou_xywh((0, 0, 10, 10), (10, 0, 10, 10)) == 0.0
    assert iou_xywh((0, 0, 0, 0), (0, 0, 0, 0)) == 0.0               # 并集 0 不除零


def test_two_conventions_differ():
    a, b = (1800, 1000, 1850, 1060), (1800, 1060, 1850, 1120)
    assert iou_xywh(a, b) > 0.8 and iou_xyxy(a, b) == 0.0
