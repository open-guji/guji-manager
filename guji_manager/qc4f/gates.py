"""4f 质量控制出口门禁与 SCADA/TVQ 指标键定义。

统一前缀：`BOOK.<book_id>.ALL.QC4F.<KEY>`
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

# 出口门禁阈值（可被各书覆盖）
DEFAULT_GATES: dict[str, dict[str, Any]] = {
    "SEG_DEFECT_GEOM_FLAGGED": {"op": "==", "target": 0, "severity": "fail", "desc": "已核 seg_defect+选字格无未修几何畸变"},
    "SEG_DEFECT_CHAR_DIFF_WITH_U": {"op": "==", "target": 0, "severity": "warn", "desc": "带 u 的 seg_defect 选字与 book-text 差异"},
    "GLYPH_U_COVERAGE_RATE": {"op": ">=", "target": 0.90, "severity": "fail", "desc": "活跃刻例带稳定 u 覆盖率 ≥ 90%（剔除孤儿/过期行）"},
    "GLYPH_LABEL_DIFF_U_CNT": {"op": "==", "target": 0, "severity": "warn", "desc": "按 u 精确命中但库标≠book-text 条数"},
    "GLYPH_STALE_PROV_DIFF_CNT": {"op": "==", "target": 0, "severity": "fail", "desc": "human_stale_* 且与现行书文异标的活跃刻例"},
    "VISUAL_MEAN_LOO_COSINE": {"op": ">=", "target": 0.90, "severity": "fail", "desc": "视觉 4c 全库平均留一余弦 ≥ 0.90"},
    "VISUAL_BLANK_PATCHES": {"op": "==", "target": 0, "severity": "fail", "desc": "视觉 4c 空白切片 = 0"},
    "VISUAL_OUTLIERS_LT_035": {"op": "==", "target": 0, "severity": "warn", "desc": "视觉 4c 严重离群（<0.35）已逐个核图结清"},
    "REF4D_LACUNA_RECOVER_CNT": {"op": "==", "target": 0, "severity": "fail", "desc": "4d 独立参校本可恢复 □ 缺字已核图清零"},
    "META_V1_PROOFING_OPEN_CNT": {"op": "==", "target": 0, "severity": "fail", "desc": "text_version >= 1.0 章节不再挂 proofing=true"},
    "META_CV_PROOF_LEFTOVER": {"op": "==", "target": False, "severity": "warn", "desc": "book-text 无未清理 cv-proof/ 目录"},
}


@dataclass(frozen=True)
class GateResult:
    key: str
    value: Any
    target: Any
    op: str
    status: str  # PASS | WARN | FAIL | SKIP
    severity: str
    desc: str


def _eval_op(value: Any, op: str, target: Any) -> bool:
    if op == "==":
        return value == target
    if op == ">=":
        return value >= target
    if op == "<=":
        return value <= target
    if op == "<":
        return value < target
    if op == ">":
        return value > target
    raise ValueError(f"不支持的比较符: {op}")


def evaluate_gates(
    metrics: dict[str, Any],
    *,
    gates: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """按扁平化的 4f 指标字典评估出口门禁。

    返回 `{"overall": "PASS"|"WARN"|"FAIL", "gates": [...], "fail_keys": [...], "warn_keys": [...]}`。
    """
    spec = gates or DEFAULT_GATES
    results: list[GateResult] = []
    fail_keys: list[str] = []
    warn_keys: list[str] = []

    for key, rule in spec.items():
        if key not in metrics:
            results.append(
                GateResult(
                    key=key,
                    value=None,
                    target=rule["target"],
                    op=rule["op"],
                    status="SKIP",
                    severity=rule["severity"],
                    desc=rule["desc"],
                )
            )
            continue
        val = metrics[key]
        passed = _eval_op(val, rule["op"], rule["target"])
        if passed:
            st = "PASS"
        elif rule["severity"] == "fail":
            st = "FAIL"
            fail_keys.append(key)
        else:
            st = "WARN"
            warn_keys.append(key)
        results.append(
            GateResult(
                key=key,
                value=val,
                target=rule["target"],
                op=rule["op"],
                status=st,
                severity=rule["severity"],
                desc=rule["desc"],
            )
        )

    overall = "FAIL" if fail_keys else ("WARN" if warn_keys else "PASS")
    return {
        "overall": overall,
        "fail_keys": fail_keys,
        "warn_keys": warn_keys,
        "gates": [asdict(r) for r in results],
    }


def flatten_metrics_for_gates(
    *,
    seg_defect: dict[str, Any] | None = None,
    glyph_u: dict[str, Any] | None = None,
    visual: dict[str, Any] | None = None,
    ref4d: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """将各子模块输出的 `metrics` JSON 映射为统一门禁键。"""
    out: dict[str, Any] = {}
    if seg_defect:
        out["SEG_DEFECT_GEOM_FLAGGED"] = seg_defect.get("geom_flagged_cnt", 0)
        out["SEG_DEFECT_CHAR_DIFF_WITH_U"] = seg_defect.get("char_diff_cnt", 0)
    if glyph_u:
        out["GLYPH_U_COVERAGE_RATE"] = glyph_u.get("u_coverage_rate", 0.0)
        out["GLYPH_LABEL_DIFF_U_CNT"] = glyph_u.get("label_diff_u_cnt", 0)
        out["GLYPH_STALE_PROV_DIFF_CNT"] = glyph_u.get("stale_prov_diff_cnt", 0)
    if visual:
        out["VISUAL_MEAN_LOO_COSINE"] = visual.get("global_mean_loo_cosine", 0.0)
        out["VISUAL_BLANK_PATCHES"] = visual.get("blank_patches", 0)
        out["VISUAL_OUTLIERS_LT_035"] = visual.get("outliers_lt_035", 0)
    if ref4d:
        out["REF4D_LACUNA_RECOVER_CNT"] = ref4d.get("lacuna_recover_cnt", 0)
    if meta:
        out["META_V1_PROOFING_OPEN_CNT"] = meta.get("v1_proofing_open_cnt", 0)
        out["META_CV_PROOF_LEFTOVER"] = bool(meta.get("cv_proof_leftover", False))
    return out
