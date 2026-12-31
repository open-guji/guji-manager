"""4f-5：`book-text` `default/index.json` 元数据出口核查。

检查：
1. `text_version >= 1.0` 的章节是否仍误标 `proofing: true`；
2. 章节是否缺少 `source_pack` 或 `progress_vol`（导致 SCADA `REAL-LAND-STALE` 报警）；
3. `book-text` 同目录下是否残留 `cv-proof/` 临时产物。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_VER_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?")


def is_v1_or_higher(version: Any) -> bool:
    if version is None:
        return False
    m = _VER_RE.match(str(version).strip().lstrip("vV"))
    if not m:
        return False
    return int(m.group(1)) >= 1


def audit_index_meta(
    index_data: dict[str, Any],
    *,
    has_cv_proof_dir: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """纯函数：核查 `default/index.json` 元数据一致性。"""
    chapters = index_data.get("chapters") or index_data.get("volumes") or []
    if isinstance(chapters, dict):
        items = [{"id": k, **(v if isinstance(v, dict) else {})} for k, v in chapters.items()]
    else:
        items = [c for c in chapters if isinstance(c, dict)]

    issues: list[dict[str, Any]] = []
    v1_proofing_open: list[str] = []
    missing_source_pack: list[str] = []
    missing_progress_vol: list[str] = []

    for ch in items:
        cid = str(ch.get("file") or ch.get("id") or ch.get("vol") or ch.get("chapter") or ch.get("n") or "")
        ver = ch.get("text_version") or ch.get("version")
        proofing = bool(ch.get("proofing", False))
        source_pack = ch.get("source_pack")
        progress_vol = ch.get("progress_vol")

        if is_v1_or_higher(ver) and proofing:
            v1_proofing_open.append(cid)
            issues.append(
                {
                    "chapter": cid,
                    "kind": "V1_PROOFING_STILL_TRUE",
                    "detail": f"text_version={ver}, proofing=True",
                }
            )
        if not source_pack:
            missing_source_pack.append(cid)
            issues.append(
                {
                    "chapter": cid,
                    "kind": "MISSING_SOURCE_PACK",
                    "detail": f"text_version={ver}",
                }
            )
        if not progress_vol:
            missing_progress_vol.append(cid)
            issues.append(
                {
                    "chapter": cid,
                    "kind": "MISSING_PROGRESS_VOL",
                    "detail": f"text_version={ver}",
                }
            )

    if has_cv_proof_dir:
        issues.append(
            {
                "chapter": "ALL",
                "kind": "CV_PROOF_LEFTOVER",
                "detail": "存在未清理的 cv-proof/ 目录",
            }
        )

    metrics = {
        "step": "4f-index-meta",
        "chapters_total": len(items),
        "v1_proofing_open_cnt": len(v1_proofing_open),
        "missing_source_pack_cnt": len(missing_source_pack),
        "missing_progress_vol_cnt": len(missing_progress_vol),
        "cv_proof_leftover": has_cv_proof_dir,
        "v1_proofing_open": v1_proofing_open,
        "missing_source_pack": missing_source_pack,
    }
    return issues, metrics


def run_index_meta_audit(bt_default_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    index_path = bt_default_dir / "index.json"
    if not index_path.exists():
        raise FileNotFoundError(f"未找到 {index_path}")
    data = json.loads(index_path.read_text(encoding="utf-8"))
    has_cv_proof = (bt_default_dir / "cv-proof").exists() or (bt_default_dir.parent / "cv-proof").exists()
    return audit_index_meta(data, has_cv_proof_dir=has_cv_proof)
