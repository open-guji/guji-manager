"""同义异体字「待核池」的判法（叶子模块）：放行回库（ops.lib_backfill）和人裁／AI 入库（feedback.consumers）共用。"""
from __future__ import annotations


def has_variant_partner(ch: str) -> bool:
    """放行字在 cv 里有登记的异体伴字。缺函数／异常当没有（旧 cv 不拦）。"""
    try:
        from ._cv import variant_partners
        return bool(variant_partners(ch))
    except Exception:      # noqa: BLE001
        return False
