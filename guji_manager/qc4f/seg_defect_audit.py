"""4f-1：D1 `seg_defect` + 已选字 与 `book-text` 坐标框畸变对账。

检查两类高风险问题：
1. 用户已标切分有问题（`kind='seg_defect'`），但仍看得出字并选了字（`value != ''`）；
2. 这些格在现行 `book-text` `default/*.cord.json` 里的坐标框是否畸变（过宽/过窄/过高/过扁/吃左外框）。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .d1 import query_sql

# 殿本 1600x2600 量级常见字框阈值，可通过参数覆盖
DEFAULT_GEOM_THRESHOLDS = {
    "wide_w": 165,
    "narrow_w": 55,
    "tall_h": 155,
    "short_h": 35,
    "left_edge_x": 45,
}


@dataclass(frozen=True)
class SegDefectAuditRow:
    vol: str
    cell_key: str
    u: str | None
    vote_char: str
    bt_char: str
    current_key: str
    status: str  # FOUND_CHAR_MATCH | FOUND_CHAR_DIFF | KEY_MOVED | NOT_FOUND_IN_CURRENT
    bbox: list[int] | None
    geom_flags: str
    decided_at: str


def check_bbox_flags(
    bbox: list[int] | tuple[int, ...] | None,
    thresholds: dict[str, int] | None = None,
) -> list[str]:
    """根据 `[x, y, w, h]` 返回几何畸变标签列表。"""
    if not bbox or len(bbox) < 4:
        return []
    th = {**DEFAULT_GEOM_THRESHOLDS, **(thresholds or {})}
    x, _y, w, h = (int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3]))
    flags: list[str] = []
    if w >= th["wide_w"]:
        flags.append(f"WIDE({w})")
    if w <= th["narrow_w"]:
        flags.append(f"NARROW({w})")
    if h >= th["tall_h"]:
        flags.append(f"TALL({h})")
    if h <= th["short_h"]:
        flags.append(f"SHORT({h})")
    if x <= th["left_edge_x"]:
        flags.append(f"LEFT_EDGE({x})")
    return flags


def _iter_char_cells(char_data: dict[str, Any]):
    """兼容 dict 与 v0.6 list 结构的 `pages -> columns/cols -> cells`，yield `(key, u, char)`。"""
    pages = char_data.get("pages") or {}
    if isinstance(pages, dict):
        page_iter = list(pages.items())
    elif isinstance(pages, list):
        page_iter = [
            (str(p.get("page") if p.get("page") is not None else p.get("id") or i), p)
            for i, p in enumerate(pages, 1)
            if isinstance(p, dict)
        ]
    else:
        return
    for page_id, page_obj in page_iter:
        cols = page_obj.get("cols") or page_obj.get("columns") or {}
        if isinstance(cols, dict):
            for col_id, col_obj in cols.items():
                cells = col_obj.get("cells") if isinstance(col_obj, dict) else col_obj
                if isinstance(cells, dict):
                    for idx, c in cells.items():
                        key = f"{page_id}:{col_id}:{idx}"
                        if isinstance(c, dict):
                            u = c.get("u")
                            ch = c.get("c") or c.get("char") or c.get("text") or ""
                            yield (str(c.get("a") or key), (str(u) if u is not None else None), str(ch))
                        else:
                            yield key, None, str(c)
        elif isinstance(cols, list):
            for col_obj in cols:
                col_id = col_obj.get("col") if col_obj.get("col") is not None else col_obj.get("id")
                for pos, c in enumerate(col_obj.get("cells") or [], 1):
                    if not isinstance(c, dict):
                        continue
                    idx = c.get("idx") if c.get("idx") is not None else (c.get("id") or pos)
                    key = str(c.get("a") or f"{page_id}:{col_id}:{idx}")
                    u = c.get("u")
                    ch = c.get("c") or c.get("char") or c.get("text") or ""
                    yield key, (str(u) if u is not None else None), str(ch)


def _iter_cord_boxes(cord_data: dict[str, Any]) -> dict[str, list[int]]:
    """提取 `page:col:idx -> [x, y, w, h]` 映射（兼容 dict 与 v0.6 list 及页级 `cells`）。"""
    out: dict[str, list[int]] = {}
    pages = cord_data.get("pages") or {}
    if isinstance(pages, dict):
        page_iter = list(pages.items())
    elif isinstance(pages, list):
        page_iter = [
            (str(p.get("page") if p.get("page") is not None else p.get("id") or i), p)
            for i, p in enumerate(pages, 1)
            if isinstance(p, dict)
        ]
    else:
        return out
    for page_id, page_obj in page_iter:
        # v0.6: cells directly under page with 'a' and 'box'
        page_cells = page_obj.get("cells")
        if isinstance(page_cells, list):
            for c in page_cells:
                if not isinstance(c, dict):
                    continue
                bbox = c.get("box") or c.get("bbox")
                key = c.get("a")
                if key and isinstance(bbox, list) and len(bbox) >= 4:
                    out[str(key)] = [int(v) for v in bbox[:4]]
        elif isinstance(page_cells, dict):
            for k, c in page_cells.items():
                bbox = (c.get("box") or c.get("bbox")) if isinstance(c, dict) else c
                if isinstance(bbox, list) and len(bbox) >= 4:
                    out[str(k)] = [int(v) for v in bbox[:4]]
        cols = page_obj.get("cols") or page_obj.get("columns") or {}
        if isinstance(cols, dict):
            for col_id, col_obj in cols.items():
                cells = col_obj.get("cells") if isinstance(col_obj, dict) else col_obj
                if isinstance(cells, dict):
                    for idx, c in cells.items():
                        bbox = (c.get("box") or c.get("bbox")) if isinstance(c, dict) else c
                        if isinstance(bbox, list) and len(bbox) >= 4:
                            out[f"{page_id}:{col_id}:{idx}"] = [int(v) for v in bbox[:4]]
        elif isinstance(cols, list):
            for col_obj in cols:
                col_id = col_obj.get("col") if col_obj.get("col") is not None else col_obj.get("id")
                for pos, c in enumerate(col_obj.get("cells") or [], 1):
                    if not isinstance(c, dict):
                        continue
                    idx = c.get("idx") if c.get("idx") is not None else (c.get("id") or pos)
                    bbox = c.get("box") or c.get("bbox")
                    key = str(c.get("a") or f"{page_id}:{col_id}:{idx}")
                    if isinstance(bbox, list) and len(bbox) >= 4:
                        out[key] = [int(v) for v in bbox[:4]]
    return out


def _normalize_vol(raw_vol: Any) -> str:
    s = str(raw_vol or "").strip()
    m = re.search(r"(\d+)", s)
    return m.group(1).zfill(2) if m else s


def audit_seg_defect_rows(
    defect_rows: list[dict[str, Any]],
    bt_by_vol: dict[str, tuple[dict[str, Any], dict[str, list[int]]]],
    *,
    thresholds: dict[str, int] | None = None,
) -> tuple[list[SegDefectAuditRow], dict[str, Any]]:
    """纯函数：对账 `seg_defect` + 选字行与 `book-text` 字符/坐标。

    `bt_by_vol` 为 `{vol: ({key_or_u_index}, cord_boxes)}`。
    """
    seen: set[tuple[str, str, str]] = set()
    rows: list[SegDefectAuditRow] = []
    status_cnt: Counter[str] = Counter()
    geom_cnt = 0
    with_u = 0
    no_u = 0

    for r in defect_rows:
        vol = _normalize_vol(r.get("vol"))
        cell_key = str(r.get("cell_key") or r.get("addr") or "")
        u = str(r["u"]) if r.get("u") not in (None, "") else None
        vote_char = str(r.get("value") or "").strip()
        if not vote_char:
            continue
        dedup = (vol, u or cell_key, vote_char)
        if dedup in seen:
            continue
        seen.add(dedup)

        if u is not None:
            with_u += 1
        else:
            no_u += 1

        idx_info = bt_by_vol.get(vol)
        if not idx_info:
            status = "NOT_FOUND_IN_CURRENT"
            bt_char, cur_key, bbox = "", "", None
        else:
            char_index, cord_boxes = idx_info
            by_u = char_index.get("by_u", {})
            by_k = char_index.get("by_key", {})
            hit = None
            moved = False
            norm_key = cell_key
            if cell_key and cell_key.count(":") == 3 and cell_key.split(":", 1)[0].zfill(2) == vol:
                norm_key = cell_key.split(":", 1)[1]
            if u and u in by_u:
                cur_key, bt_char = by_u[u]
                hit = True
                if norm_key and cur_key != norm_key:
                    moved = True
            elif cell_key in by_k:
                cur_key, bt_char = cell_key, by_k[cell_key]
                hit = True
            elif norm_key in by_k:
                cur_key, bt_char = norm_key, by_k[norm_key]
                hit = True
            else:
                cur_key, bt_char = "", ""

            if not hit:
                status = "NOT_FOUND_IN_CURRENT"
                bbox = None
            elif bt_char == vote_char:
                status = "KEY_MOVED" if moved else "FOUND_CHAR_MATCH"
                bbox = cord_boxes.get(cur_key)
            else:
                status = "FOUND_CHAR_DIFF"
                bbox = cord_boxes.get(cur_key)

        flags = check_bbox_flags(bbox, thresholds)
        if flags:
            geom_cnt += 1
        status_cnt[status] += 1
        rows.append(
            SegDefectAuditRow(
                vol=vol,
                cell_key=cell_key,
                u=u,
                vote_char=vote_char,
                bt_char=bt_char,
                current_key=cur_key,
                status=status,
                bbox=bbox,
                geom_flags=";".join(flags),
                decided_at=str(r.get("decided_at") or r.get("updated_at") or ""),
            )
        )

    metrics = {
        "step": "4f-seg-defect",
        "dedup_cells": len(rows),
        "with_u": with_u,
        "no_u": no_u,
        "status_counts": dict(status_cnt),
        "geom_flagged_cnt": geom_cnt,
        "char_diff_cnt": status_cnt["FOUND_CHAR_DIFF"],
        "key_moved_cnt": status_cnt["KEY_MOVED"],
        "not_found_cnt": status_cnt["NOT_FOUND_IN_CURRENT"],
    }
    return rows, metrics


def load_book_text_vol(bt_dir: Path, vol: str) -> tuple[dict[str, dict[str, Any]], dict[str, list[int]]]:
    """读取单册 `default/{vol}.char.json` 与 `default/{vol}.cord.json`。"""
    char_path = bt_dir / f"{vol}.char.json"
    cord_path = bt_dir / f"{vol}.cord.json"
    by_u: dict[str, tuple[str, str]] = {}
    by_key: dict[str, str] = {}
    if char_path.exists():
        char_data = json.loads(char_path.read_text(encoding="utf-8"))
        for key, u, ch in _iter_char_cells(char_data):
            by_key[key] = ch
            if u:
                by_u[u] = (key, ch)
    cord_boxes: dict[str, list[int]] = {}
    if cord_path.exists():
        cord_data = json.loads(cord_path.read_text(encoding="utf-8"))
        cord_boxes = _iter_cord_boxes(cord_data)
    return {"by_u": by_u, "by_key": by_key}, cord_boxes


def run_seg_defect_audit(
    ws: str,
    bt_default_dir: Path,
    *,
    thresholds: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """查询 D1 `text_decision` (`kind='seg_defect'`, 非空 `value`) 并与本地 `book-text` 对账。"""
    sql = """
        SELECT book AS vol, cell_key, u, value, ts AS updated_at
        FROM text_decision
        WHERE ws = ?
          AND kind = 'seg_defect'
          AND value IS NOT NULL
          AND TRIM(value) != ''
        ORDER BY ts DESC
    """
    defect_rows = query_sql(sql, [ws], src="seg_defect_audit")
    vols = sorted({_normalize_vol(r.get("vol")) for r in defect_rows})
    bt_by_vol = {v: load_book_text_vol(bt_default_dir, v) for v in vols}
    rows, metrics = audit_seg_defect_rows(defect_rows, bt_by_vol, thresholds=thresholds)
    metrics["ws"] = ws
    return [asdict(r) for r in rows], metrics
