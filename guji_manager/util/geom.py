"""框的交并比。两种框口径各一个函数，名字上就分开（`swap/booktext` 曾有两个同名 `_iou` 互相覆盖，#2074）。

- ``iou_xyxy``：框是 ``(x0, y0, x1, y1)``
- ``iou_xywh``：框是 ``(x, y, w, h)``

都不夹面积：退化框（宽高为负）照公式算，与原各份副本一致；并集 ≤0 返回 0.0。空框（None／空表）由调用方自己挡。
"""
from __future__ import annotations


def iou_xyxy(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def iou_xywh(a, b) -> float:
    ix = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0
