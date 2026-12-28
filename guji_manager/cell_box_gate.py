"""刻例入库写入闸（GUJI-884，CV3 12-24；GM2 同意由 CV3 做）：刻例所属的格，字块图的框必须与书文现行格的框一致，防止刻例挂到邻格。

做法：入库的格（产物里的格址 页:列:格，框取 cell_shrink 的 bbox_page；收尾用备选切法的列取 alt_columns，同 `alt_cut.cell_shrink_columns`）
去 `cell_at.Vol` 里按同一格址找书文现行格：有 u、有 cord 框，且两框 IoU ≥ `IOU_MIN`（0.5）才放行，同时把 u 返回，入库时记进 evidence。
- 书文里没有这一册（读不到 char／cord）：**未核**，不拦（环境缺件，不当错也不当对；单列报数）。有册但没有这个格址、或没有 u、或框对不上：**不收**，单列。
- 同批多数不符整批拒（`batch_bad`：被核的格 ≥ `BATCH_MIN` 且不符的超过一半，同 manager anchor_check 的整批规矩）。
- 缺省开；`GUJI_BOX_GATE=0` 关。已有的 `GUJI_ALLOW_EVICTED_REPUSH` 等开关不受影响（本闸只在入库前多一道核，不改它们）。
叶子模块：lib_backfill 和 feedback.consumers 共用，不依赖二者。"""
from __future__ import annotations
from . import waive as _waive

import os
from pathlib import Path

IOU_MIN = 0.5
BATCH_MIN = 6


def gate_on() -> bool:
    return _waive.refuse_off("GUJI_BOX_GATE")


def pack_box(products: Path | str, page: int, col: int, slot, sub: str = "") -> list | None:
    """产物里这一格的 bbox_page（备选切法的列取 alt_columns）。读不到＝None。"""
    import json
    f = Path(products) / "cell_shrink" / f"p{int(page):04d}.json"
    try:
        j = json.loads(f.read_text(encoding="utf-8"))
        j = j.get("cell_shrink", j)
        from .alt_cut import cell_shrink_columns
        for c in cell_shrink_columns(j, products, int(page)):
            if int(c.get("col", -1)) != int(col):
                continue
            for ch in c.get("chars") or []:
                if int(ch.get("slot", -1)) == int(slot) and (ch.get("sub") or "") == (sub or ""):
                    return ch.get("bbox_page")
    except Exception:      # noqa: BLE001
        return None
    return None


def page_bbox(book: str, key: str) -> list | None:
    """新入库一律带框（GUJI 12-28，GM2 查出各书 glyph_instances.bbox 几乎全空）：这一格的页图坐标框（cell_shrink 的 bbox_page，
    右上原点页像素，同 cv 播种入库的 rec.bbox 空间）。`key`＝「册:页:列:格[ab]」，可带 v2: 前缀。读不到＝None，由调用处计数报出，别静默写空。"""
    try:
        from ._cv import products_root
        k = key[3:] if key.startswith("v2:") else key
        _b, pg, col, slot = k.split(":")
        sub = slot[-1] if slot and slot[-1] in "ab" else ""
        b = pack_box(Path(products_root()) / book, int(pg), int(col), int(slot.rstrip("ab")), sub)
        return [float(x) for x in b] if b else None
    except Exception:      # noqa: BLE001
        return None


def check_cell(v, addr: str, box, expect_u=None) -> dict:
    """一格的核：`v`＝cell_at.Vol。→ {结论: 一致|未核|不符, u, iou, 原因}。"""
    from .cell_at import _iou_xywh
    if not v.ok or not v.has_cord:
        return {"结论": "未核", "原因": "书文里没有这一册（或没有 cord）"}
    if addr not in v.by_addr:
        return {"结论": "不符", "原因": f"书文现行版本里没有这一格 {addr}"}
    u = v.by_addr[addr][0]
    if expect_u is not None and int(expect_u) != int(u):
        # 事件自己带的 u 与这个格号现在的 u 不是一个：旧格号错位（殿本 刻例改指，205 条「号≠址」），图取自这个号就是别的格
        return {"结论": "不符", "u": u, "原因": f"事件的 u={int(expect_u)} 与格号 {addr} 现在的 u={u} 不是同一格（重切后旧号错位）"}
    cord = v.box.get(addr)
    if not cord:
        return {"结论": "不符", "u": u, "原因": "现址在 cord 里没有框"}
    pg = int(addr.split(":")[0])
    if not box:
        # 备选切法没有同号框（夹注半格等）：改问 cell_at.which_cut（GM2 12-24，两边同一个函数），书文这格框与主／备选切法之一对得上就算一致
        if getattr(v, "products", None):
            from .cell_at import which_cut
            try:
                name, _why = which_cut(v, addr, cord)
            except Exception:      # noqa: BLE001
                name = ""
            if name in ("主", "备选"):
                return {"结论": "一致", "u": u, "原因": f"同号框缺，which_cut={name}"}
        return {"结论": "不符", "u": u, "原因": "字块图所在格取不到框"}
    iou = _iou_xywh(cord, box, (v.page.get(pg) or {}).get("width"))
    if iou < IOU_MIN:
        return {"结论": "不符", "u": u, "iou": round(iou, 2), "原因": f"字块图的框与现行格框 IoU={iou:.2f}<{IOU_MIN}"}
    return {"结论": "一致", "u": u, "iou": round(iou, 2)}


def batch_bad(n_checked: int, n_bad: int) -> bool:
    """被核的格够多（≥BATCH_MIN）且不符的超过一半：整批拒。"""
    return n_checked >= BATCH_MIN and n_bad * 2 > n_checked


LEAD_MIN = 0.1      # 找格：最大 IoU 要比次高至少多这么多才算唯一


def find_cell_by_box(v, page: int, box) -> str | None:
    """同页里与 `box`（产物 bbox_page）IoU 最大且 ≥IOU_MIN 的书文格址；要唯一（领先次高 ≥LEAD_MIN），否则 None。"""
    from .cell_at import _iou_xywh
    if not box or not getattr(v, "has_cord", False):
        return None
    w = (v.page.get(int(page)) or {}).get("width")
    sc = sorted(((_iou_xywh(b, box, w), a) for a, b in v.box.items()
                 if b and a.split(":")[0] == str(int(page))), reverse=True)
    if not sc or sc[0][0] < IOU_MIN:
        return None
    if len(sc) > 1 and sc[0][0] - sc[1][0] < LEAD_MIN:
        return None
    return sc[0][1]
