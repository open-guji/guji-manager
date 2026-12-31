"""4f 质量控制（QC）通用工具包。

把殿本《欽定四庫全書總目》收尾期间验证过的 5 类质量核查脚本沉淀为可复用模块：
1. `seg_defect_audit`：D1 `seg_defect` + 选字与现行 `book-text` `cord.json` 几何畸变对账
2. `glyph_u_audit`：D1 `glyph_instances` `u` 覆盖率、标签一致性、过期来源（只读，导出回填计划供正式推库）
3. `glyph_visual_audit`：字形库 256×256 切片的 20×20 墨量余弦聚类、离群与特殊字自检（视觉 4c）
4. `ref_diff_audit`：独立参校本（如 `wyg-cd` / Wikisource）逐卷对齐，专查 `□` 缺字恢复与罕见替换（4d）
5. `index_meta_audit`：`book-text` `default/index.json` 元数据出口核查（`proofing`、`source_pack`、`progress_vol`）

出口门禁与 SCADA/TVQ 指标键见 `gates.py`。
"""

from __future__ import annotations

QC4F_VERSION = "0.1.0"
METRIC_PREFIX = "BOOK.{book_id}.ALL.QC4F"

__all__ = [
    "QC4F_VERSION",
    "METRIC_PREFIX",
]
