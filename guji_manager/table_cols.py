"""表格页大列号判断：用 cv `core/table_cols.is_table_col`，旧 cv 没有就回退 col≥100000（CV1 table_cells.md）。"""
from __future__ import annotations

TABLE_COL_BASE = 100000

try:
    from open_guji_cv.core.table_cols import is_table_col  # type: ignore
except ImportError:           # 旧 cv
    def is_table_col(col: int) -> bool:
        return col >= TABLE_COL_BASE
