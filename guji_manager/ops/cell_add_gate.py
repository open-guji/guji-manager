"""补格前的三项检查（12-25 GM2；GM4 疑假格清单 93 格、我们 49 页补格撤回的教训）。

补一个新格（书文里原来没有、只因包里有而补）之前必须同时满足：
  1. 包里有这格（有框）；
  2. 框不是几像素的细条／页边线（短边 ≥ MIN_SIDE，且不是整列宽的扁条落在页底／页顶边线带）；
  3. 框内有墨（黑像素比 ≥ MIN_INK）。
任一不满足就**不补**，把原因报出来（调用方留空位、挂待审或交人看）。缺省开；环境变量 GUJI_CELL_ADD_GATE=0 才关。
"""
from __future__ import annotations

import os

MIN_SIDE = 12          # 短边像素（账内极小框格 <12 的 121 格里绝大多数是假格）
MIN_INK = 0.06         # 框内墨占比
BAND_W = 100           # 页边线带：宽 ≥ 此值、高 ≤ BAND_H，且贴近页顶／页底
BAND_H = 25
WIDE_MIN_W = 150       # 宽扁提醒：同 seg_check JZFLAT 的数值（只提醒不拦，12-28 殿本 21:225:1:2 整格装两个夹注字被补成 2a/2b）
WIDE_ASPECT = 1.5


def enabled() -> bool:
    return os.environ.get("GUJI_CELL_ADD_GATE", "1") != "0"


def check(box, ink, page_h=None, in_pack=True) -> str | None:
    """返回 None＝可补；否则返回不能补的原因（中文一句）。box=[x,y,w,h]（像素），ink=框内墨占比或 None（读不到图）。"""
    if not enabled():
        return None
    if not in_pack or not box:
        return "包里没有这格"
    x, y, w, h = box
    if min(w, h) < MIN_SIDE:
        return f"框太小（{w}×{h}，短边<{MIN_SIDE}）"
    if w >= BAND_W and h <= BAND_H and (y < 200 or (page_h and y > page_h - 200) or (not page_h and y >= 2500)):
        return f"框是页边线带（{w}×{h} 在 y={y}）"
    if ink is not None and ink < MIN_INK:
        return f"框内几乎没墨（{ink:.3f}<{MIN_INK}）"
    return None


def warn(box) -> str | None:
    """补格时的**提醒**（不拦截，check 才拦）：框宽扁（宽≥150 且 宽/高≥1.5，数值同 seg_check JZFLAT）＝可能是两个夹注字并成一格，
    补格前看图、要拆就先改切分。返回提醒原因或 None。要新阈值或硬拦，找 CV 定。"""
    if not box or not enabled():
        return None
    _, _, w, h = box
    if h > 0 and w >= WIDE_MIN_W and w / h >= WIDE_ASPECT:
        return f"框宽扁（{w}×{h}，宽/高={w / h:.2f}），疑夹注两字并成一格，补格前看图"
    return None
