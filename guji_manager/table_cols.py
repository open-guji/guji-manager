"""表格页大列号判断：用 cv `core/table_cols.is_table_col`（走 _cv 门面），旧 cv 没有就回退 col≥100000（CV1 table_cells.md）。"""
from __future__ import annotations

TABLE_COL_BASE = 100000

try:
    from ._cv import is_table_col  # type: ignore
except (ImportError, AttributeError):           # 旧 cv
    def is_table_col(col: int) -> bool:
        return col >= TABLE_COL_BASE


def cell_col(cell: str) -> int | None:
    """格号（`页:列:格` 或 `书:页:列:格`，格可带 a/b）→ 列号；认不出 None。"""
    parts = str(cell or "").split(":")
    if len(parts) < 3:
        return None
    try:
        return int(parts[-2])
    except ValueError:
        return None


def drop_table_cells(cells: list[dict]) -> tuple[list[dict], list[str]]:
    """出待审前挂起表格格（col≥100000，CV4/CV0 12-22）：不进网站队列、不新增原因码；返回 (正文格, 被挂起的格号)。
    挂起不等于消失：调用方要把挂起格数单列报出；书文照留 □。正文格原样、顺序不变。"""
    kept, held = [], []
    for c in cells:
        key = c.get("cell") or c.get("a") or ""
        col = cell_col(key)
        if col is not None and is_table_col(col):
            held.append(key)
        else:
            kept.append(c)
    return kept, held
