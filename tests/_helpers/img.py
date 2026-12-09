"""造字形小图（PNG 字节），给 GlyphDB.admit_instance 之类当切片。``k`` 不同，图就不同（sha 不同）。"""
from __future__ import annotations

import cv2
import numpy as np


def rect_png(k: int = 0) -> bytes:
    """64×64 白底黑框，框的左边与下边随 ``k`` 内缩。"""
    img = np.full((64, 64), 255, np.uint8)
    cv2.rectangle(img, (10 + k, 10), (50, 50 - k), 0, 3)
    return cv2.imencode(".png", img)[1].tobytes()


def rect_line_png(k: int = 0) -> bytes:
    """80×80 白底黑框加一道斜线，``k`` 取模后变框与线的位置（k 很大也不出界）。"""
    img = np.full((80, 80), 255, np.uint8)
    cv2.rectangle(img, (6 + k % 20, 10), (70, 70 - k % 15), 0, 4)
    cv2.line(img, (10, 10 + k % 30), (70, 40), 0, 3)
    return cv2.imencode(".png", img)[1].tobytes()
