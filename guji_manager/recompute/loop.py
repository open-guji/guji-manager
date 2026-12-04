"""W6／W7 定时一趟（GM2 本线）：认页 → 出单 →（B）交单 →（C）读闸、标 main、land、读回、写账。

按 ``recompute.level()`` 走到哪一级为止；``off`` 什么都不做。实现随 W6／W7。
"""
from __future__ import annotations


def once(*, books: list[str] | None = None, dry: bool = True) -> dict:
    raise NotImplementedError("W6：GM2 本线实现")
