"""换图重拆后给带框确认事件补新图坐标的锚（12-23 CV0／GM2）。

`uid advance --shift-revs` 只挪账；事件（人裁／AI 钉）自带的框 ``anchor.bbox`` 还是旧图坐标，cv 按框绑，会掉绑或静默绑到邻列
（三国志 14 册 29 条 AI 带框确认：不补锚 绑对 0／退待审 20／绑错 9；按平移补锚 绑对 26／作废 3／绑错 0）。
这里不改原事件：按同一张页表平移（右上原点：x 挪右缘、y 挪上缘）算出新框，追加一行补锚档（``feedback/anchors/<册>.jsonl``），
锚里写新页表 ``source_rev``（cv 只在页表现行 rev 等于它时才优先用）；再和「u 在新账行里对应的格」的框互核，对不上不写、报出来挂待审。"""
from __future__ import annotations

ANCHOR_SPACE = "raw_page_px@top-right"
IOU_MIN = 0.3
BOX_IOU_MIN = 0.5      # u 在新账行里找不到时改按框认格：重合要过半，
BOX_IOU_SECOND = 0.3   # 且第二名不能也压得上（避免框骑在两格中间）


def _iou(a, b) -> float:
    x = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    i = x * y
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def plan(items: list[dict], shifts: dict[int, tuple[float, float]], cell_box, new_rev: int, old_rev: int | None = None, match_box=None):
    """items：[{event, key, ts, shape, u, page, bbox}]（bbox 是旧图右上原点坐标）；shifts：{页: (dx右缘, dy)}；
    cell_box(page, u) → (bbox, cell_key) 或 (None, 原因)。→ (补锚档行, 报出的 [{event, key, u, why, ...}])。
    match_box(page, bbox) → [(iou, cell_key, 现行读字), …]（按 iou 降序）：u 取不到时的退路——账把号记成已消失不一定格真没了
    （12-23 三国志14：补回一列、列号右移，仕／逋 两格原样在，账里却记 gone）。新框认出唯一一格且读字＝裁定的字才写行
    （evidence.method=shift+char，带 u_lost），否则照旧报出。"""
    rows, bad = [], []
    for it in items:
        pg = int(it["page"])
        sh = it.get("shift") or shifts.get(pg)         # 事件自带的平移（按它自己的裁决时间算出的旧 rev）优先
        if not sh:
            continue
        dx, dy = sh
        x0, y0, x1, y1 = it["bbox"]
        nb = [round(float(x0) + dx, 2), round(float(y0) + dy, 2), round(float(x1) + dx, 2), round(float(y1) + dy, 2)]
        cb, cell = cell_box(pg, it["u"]) if it.get("u") is not None else (None, "事件没有 u，没法互核")
        method, extra = "shift", {}
        if cb is None:
            why = f"互核取不到 u 对应的格：{cell}"
            hits = match_box(pg, nb) if match_box is not None else []
            top = hits[0] if hits else None
            unique = top is not None and top[0] >= BOX_IOU_MIN and (len(hits) < 2 or hits[1][0] < BOX_IOU_SECOND)
            if not (unique and it.get("shape") and top[2] == it["shape"]):
                if top is not None and top[0] > 0:
                    why += f"；按框最像 {top[1]}（IoU {top[0]:.2f}，现读「{top[2] or '—'}」），与裁定「{it.get('shape') or '—'}」对不上或不唯一"
                elif match_box is not None:
                    why += "；新框处没有格"
                bad.append({"event": it["event"], "key": it["key"], "u": it.get("u"), "why": why, "new_bbox": nb, "u_lost": True})
                continue
            v, cell, method, extra = top[0], top[1], "shift+char", {"u_lost": True}
        else:
            v = _iou(nb, cb)
        if v < IOU_MIN:
            bad.append({"event": it["event"], "key": it["key"], "u": it.get("u"), "cell": cell, "iou": round(v, 2),
                        "why": f"补锚的新框与 u 找到的格 {cell} 对不上（IoU {v:.2f} < {IOU_MIN}），不写，挂待审", "new_bbox": nb})
            continue
        rows.append({"event": it["event"], "key": it["key"], "ts": it.get("ts"), "shape": it.get("shape"),
                     "anchor": {"v": 1, "space": ANCHOR_SPACE, "bbox": nb, "source": "shift:revs", "source_rev": int(new_rev)},
                     "evidence": {"method": method, **extra, "from_bbox": [round(float(x), 2) for x in it["bbox"]], "dx": dx, "dy": dy,
                                  "from_rev": it.get("old_rev", old_rev), "u": it.get("u"), "cell": cell, "iou": round(v, 2)}})
    return rows, bad
