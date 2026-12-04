"""W1 认页（会话①做）：中心库游标之后的事件 → ``Trigger`` 列表。

口径（设计第三节、4.1）：
- 只捡事件本身指名的页（钉子 anchor.page、带页号键的页号、u→账得出的页），**不按「过期」捡页**；
- 钉子类与 ``guji seg pins-stale`` 的「未生效」交叉核，两路对不上的页列进余项；
- 排除名单里的册跳过（``ledger.excluded``）。
可复用 ``jobs.auto_pages.changed_pages``（人裁、AI 裁定按 rev 认页）。
"""
from __future__ import annotations

from .model import Trigger


def since(book: str, rev_from: int, rev_to: int | None = None, *, conn=None) -> list[Trigger]:
    """书 ``book`` 在 (rev_from, rev_to] 之间入库的触发事件。"""
    raise NotImplementedError("W1：会话①实现")
