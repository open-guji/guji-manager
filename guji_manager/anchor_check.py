# -*- coding: utf-8 -*-
"""写入口按现行切分产物核「锚框绑得上不」（GM2 12-24，KX 建议）。

起因：康熙整簇 295 格写了 R-kx-cluster-1224r，锚框取的是书文 cord.json 里镜像的框，source_rev 闸和读回都没看出来，
295 条里只有 4 条绑得上现格（KX 另写 1224rb 顶替）。绑定表（cv feedback/bindings）要在读口才算；这里在写入口先对一遍：

对每个带 bbox、格键能拆出 页:列:格 的事件，取现行 Step3 切分产物里同编号格的框，算 IoU：
- ≥ 0.5：ok；
- < 0.5 且别的格有 ≥ 0.85 重合：``别格``（框落在别的编号上，绑定会 rebound；提示）；
- < 0.5 且没有格对得上：``对不上``（镜像／别的坐标系的典型样子）。
没有现行产物（没拉包、册没切分）→ ``无产物``，不拦、只提示一次（不核）。

模式（环境变量 GUJI_ANCHOR_CHECK）：``warn``（缺省，stderr 列前 5 条）／``reject``（有「对不上」就拒写，抛 ValueError）／``off``。
缺省选 warn 的理由：补写旧人裁（reanchor、ZM 重写）合法地带着旧框，一刀拒会挡住它们；新写人裁的脚本（from-artifact 等不带框，
写带 cord 框的整簇脚本）要拦的话自己设 reject。核一次约每页读一个产物文件（本机有包时毫秒级；没包就不核、零开销）。"""
from __future__ import annotations

import os
import sys
from typing import Callable

IOU_OK = 0.5
IOU_ELSE = 0.85


def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def judge(bbox, key: str, cells: dict) -> str:
    """cells：{格键后缀 "页:列:格"（可带 a/b）: 框}（同一页）。返回 ok／别格／对不上／无格。"""
    here = cells.get(key)
    if here is None:
        return "无格"
    if iou(bbox, here) >= IOU_OK:
        return "ok"
    if any(iou(bbox, b) >= IOU_ELSE for k, b in cells.items() if k != key):
        return "别格"
    return "对不上"


def _store_cells(book: str, page: int) -> dict | None:
    """现行产物里这一页各格的框：{"页:列:格[子]": bbox}；读不到返回 None。"""
    try:
        from open_guji_cv.feedback.bindings import _cell_index
        from open_guji_cv.core.spec import page_key
        from open_guji_cv.products.kinds.cells import CELLS_KIND  # noqa: F401
        from open_guji_cv.products.store import ProductStore
        from open_guji_cv.report.slots import CELLS_KIND as CK, cells_step
        cur = ProductStore().read(book, cells_step(book), page_key(page), CK)
    except Exception:  # noqa: BLE001
        return None
    if cur is None:
        return None
    return {f"{page}:{col}:{slot}{sub}": bb for (col, slot, sub), (bb, _k) in _cell_index(cur).items()}


def check_events(evs: list[dict], cells_of: Callable[[str, int], dict | None] = _store_cells, mode: str | None = None) -> dict:
    """事件 dict（cv 信封）列表 → {'对不上': [...], '别格': [...], '无产物': n, 'ok': n, '无框': n}；按模式提示或拒写。"""
    mode = (mode or os.environ.get("GUJI_ANCHOR_CHECK") or "warn").lower()
    out = {"ok": 0, "无框": 0, "无产物": 0, "无格": 0, "别格": [], "对不上": []}
    if mode == "off":
        return out
    memo: dict = {}
    for e in evs:
        t = e.get("target") or {}
        a = t.get("anchor") or {}
        bb = a.get("bbox")
        key = str(t.get("key") or "")
        parts = key.removeprefix("v2:").split(":")
        if not bb or len(bb) != 4 or len(parts) < 4 or not parts[1].isdigit():
            out["无框"] += 1
            continue
        book, page = parts[0], int(parts[1])
        if (book, page) not in memo:
            memo[(book, page)] = cells_of(book, page)
        cells = memo[(book, page)]
        if cells is None:
            out["无产物"] += 1
            continue
        r = judge(bb, ":".join(parts[1:4]), cells)
        if r == "ok":
            out["ok"] += 1
        elif r == "无格":
            out["无格"] += 1
        else:
            out[r].append(e.get("id"))
    bad = out["对不上"]
    if bad or out["别格"]:
        msg = f"锚框核对：对不上 {len(bad)}、框落在别格 {len(out['别格'])}（ok {out['ok']}）；前几条 {(bad + out['别格'])[:5]}"
        if mode == "reject" and bad:
            raise ValueError(msg + "。锚框与现行切分产物对不上（镜像／别的坐标系？），拒写")
        print("⚠ " + msg, file=sys.stderr)
    if out["无产物"] and not (bad or out["别格"]):
        print(f"⚠ 锚框核对：{out['无产物']} 条没有现行切分产物，未核（本机没拉包？）", file=sys.stderr)
    return out
