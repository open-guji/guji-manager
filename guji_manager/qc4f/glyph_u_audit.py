"""4f-2：字形库活跃刻例 `u` 覆盖率、书文一致性与受守卫的 `raw.u` 回填。

踩坑提醒（务必遵守）：
- `glyph_instances.source_id` 在 v2 管线里统一写 `'v2'`，**绝对不能**从 `source_id` 解析册号；
  必须从 `instance_id` 提取 `vol(\\d{1,3})`（兼容 `v2:vol05:...` 与 `v2:05:...` 两种格式）。
- 回填 `raw.u` 仅对 `(vol, a, label == bt_char)` 精确命中的记录执行，跳过孤儿/异标/过期行。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from .d1 import query_sql

_VOL_RE = re.compile(r"(?:^|:)vol(\d{1,3})(?::|$)", re.IGNORECASE)
_BARE_VOL_RE = re.compile(r"^v2:(\d{1,3}):", re.IGNORECASE)


def parse_vol_from_instance_id(instance_id: str) -> str:
    """从 `instance_id` 解析两位/三位册号；不读取 `source_id`。"""
    s = str(instance_id or "").strip()
    m = _VOL_RE.search(s)
    if not m:
        m = _BARE_VOL_RE.search(s)
    if not m:
        return ""
    return m.group(1).zfill(2)


def extract_u_from_raw(raw: Any) -> str | None:
    """从 `glyph_instances.raw` JSON 字符串或 dict 中提取稳定 `u`。"""
    obj = raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            return None
    if not isinstance(obj, dict):
        return None
    u = obj.get("u")
    if u in (None, ""):
        return None
    return str(u)


def extract_addr_from_instance(inst: dict[str, Any]) -> str:
    """提取格地址 `page:col:idx`（优先 `raw.a`，回退 `instance_id` 末尾三段）。"""
    raw = inst.get("raw")
    obj = raw
    if isinstance(raw, str):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            obj = {}
    if isinstance(obj, dict) and obj.get("a"):
        return str(obj["a"])
    iid = str(inst.get("instance_id") or "")
    parts = iid.split(":")
    if len(parts) >= 4:
        return ":".join(parts[-3:])
    return ""


def audit_glyph_instances(
    instances: list[dict[str, Any]],
    bt_index_by_vol: dict[str, dict[str, dict[str, Any]]],
    *,
    evicted_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    """纯函数：核查活跃刻例的 `u` 覆盖率、书文一致性、过期来源，并生成可安全回填的 `raw.u` 计划。

    返回 `(issues, metrics, backfill_plan)`。
    """
    evicted = evicted_ids or set()
    active = 0
    with_u = 0
    missing_u = 0
    match_u = 0
    match_a = 0
    label_diff_u = 0
    label_diff_a = 0
    missing_cell = 0
    stale_active = 0
    stale_diff = 0
    status_counts: Counter[str] = Counter()
    issues: list[dict[str, Any]] = []
    backfill_plan: list[dict[str, Any]] = []

    for inst in instances:
        iid = str(inst.get("instance_id") or "")
        if iid in evicted:
            continue
        active += 1
        vol = parse_vol_from_instance_id(iid)
        label = str(inst.get("label") or "").strip()
        prov = str(inst.get("provenance") or inst.get("prov") or "")
        raw_u = extract_u_from_raw(inst.get("raw"))
        addr = extract_addr_from_instance(inst)
        if raw_u is not None:
            with_u += 1
        else:
            missing_u += 1

        is_stale = prov.startswith("human_stale_")
        if is_stale:
            stale_active += 1

        v_idx = bt_index_by_vol.get(vol) or {"by_u": {}, "by_key": {}}
        by_u = v_idx.get("by_u", {})
        by_key = v_idx.get("by_key", {})

        status = ""
        bt_char = ""
        matched_u = None
        if raw_u and raw_u in by_u:
            _k, bt_char = by_u[raw_u]
            if label == bt_char:
                status = "MATCH_U"
                match_u += 1
            else:
                status = "LABEL_DIFF_U"
                label_diff_u += 1
                if is_stale:
                    stale_diff += 1
        elif addr and addr in by_key:
            cell_info = by_key[addr]
            if isinstance(cell_info, tuple):
                matched_u, bt_char = cell_info
            else:
                matched_u, bt_char = None, str(cell_info)
            if label == bt_char:
                status = "MATCH_ADDR"
                match_a += 1
                if raw_u is None and matched_u is not None:
                    backfill_plan.append(
                        {
                            "instance_id": iid,
                            "vol": vol,
                            "addr": addr,
                            "label": label,
                            "u": str(matched_u),
                        }
                    )
            else:
                status = "LABEL_DIFF_ADDR"
                label_diff_a += 1
                if is_stale:
                    stale_diff += 1
        else:
            status = "MISSING_CELL"
            missing_cell += 1

        status_counts[status] += 1
        if status != "MATCH_U" or raw_u is None or is_stale:
            if status in ("LABEL_DIFF_U", "LABEL_DIFF_ADDR", "MISSING_CELL") or is_stale or raw_u is None:
                issues.append(
                    {
                        "instance_id": iid,
                        "vol": vol,
                        "addr": addr,
                        "u": raw_u or "",
                        "lib_label": label,
                        "bt_char": bt_char,
                        "status": status,
                        "provenance": prov,
                    }
                )

    u_cov = (with_u / active) if active else 0.0
    bt_match = ((match_u + match_a) / active) if active else 0.0
    metrics = {
        "step": "4c-glyph-u",
        "active_instances": active,
        "with_u_cnt": with_u,
        "missing_u_cnt": missing_u,
        "u_coverage_rate": round(u_cov, 6),
        "bt_match_cnt": match_u + match_a,
        "bt_match_rate": round(bt_match, 6),
        "match_u_cnt": match_u,
        "match_addr_cnt": match_a,
        "label_diff_u_cnt": label_diff_u,
        "label_diff_addr_cnt": label_diff_a,
        "missing_cell_cnt": missing_cell,
        "stale_prov_active_cnt": stale_active,
        "stale_prov_diff_cnt": stale_diff,
        "backfill_candidates": len(backfill_plan),
        "status_counts": dict(status_counts),
    }
    return issues, metrics, backfill_plan


def fetch_active_glyph_instances(ws: str) -> list[dict[str, Any]]:
    """从 D1 查询指定工作区排除 `glyph_evictions` 后的活跃刻例。"""
    sql = """
        SELECT gi.instance_id, gi.label, gi.raw, gi.patch_sha,
               ga.provenance
        FROM glyph_instances gi
        LEFT JOIN glyph_admissions ga ON ga.ws = gi.ws AND ga.instance_id = gi.instance_id
        LEFT JOIN glyph_evictions ge ON ge.ws = gi.ws AND ge.instance_id = gi.instance_id
        WHERE gi.ws = ? AND ge.instance_id IS NULL
    """
    return query_sql(sql, [ws], src="glyph_u_audit")
