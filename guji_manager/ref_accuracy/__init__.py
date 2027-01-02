"""参校本准确性对照报告（`guji ref-accuracy` / `guji-manager ref-accuracy`）。

把本书 `book-text`（`default/*.char.json`）与一个或多个通行电子参校本逐册逐字对齐：
- 单字替换四分类：`TYPO_OR_TEXT_DIFF` / `JI_YI_SI` / `VARIANT` / `UNICODE_MISSING`（严格互斥）；
- 覆盖 BMP + CJK Ext A–J（含 Unicode 17.0 `U+323B0–U+3347F`）+ PUA + 占位符 `□/▣/〓`；
- 非 1 对 1 差异（`ins_1 / del_1 / multi_rep`）多方共识明细与跳空槽位高优先级报警；
- 对称 4-gram 反向检验与可对外分享的 Markdown 报告输出。
"""

from .classify import (
    CJK_RE,
    DEFAULT_NON_VARIANTS,
    JI_YI_SI,
    PLACEHOLDERS,
    WOODBLOCK_VARIANTS,
    are_variants,
    build_variant_graph,
    classify_substitution,
    is_ext,
    is_pua,
    load_opencc,
)
from .compare import (
    build_indel_consensus,
    compare_edition,
    detect_skipped_slot,
    ngram_consensus_check,
    run_comparison,
)
from .loader import load_book_default, load_ref_dir, load_ref_txt
from .render import render_indel_consensus_md, render_markdown

__all__ = [
    "CJK_RE",
    "DEFAULT_NON_VARIANTS",
    "JI_YI_SI",
    "PLACEHOLDERS",
    "WOODBLOCK_VARIANTS",
    "are_variants",
    "build_indel_consensus",
    "build_variant_graph",
    "classify_substitution",
    "compare_edition",
    "detect_skipped_slot",
    "is_ext",
    "is_pua",
    "load_book_default",
    "load_opencc",
    "load_ref_dir",
    "load_ref_txt",
    "ngram_consensus_check",
    "render_indel_consensus_md",
    "render_markdown",
    "run_comparison",
]
