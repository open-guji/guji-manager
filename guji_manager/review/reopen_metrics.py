"""对账被「已有人答过又没写重问理由」拦下的张数 → 中心库 progress_metric（GM2 12-28，GM4 定）。

一行＝（book_id, vol, section=review, key=reopen_blocked）；value＝本次对账被拦的张数，detail.cells＝前 20 个格号，writer=pending-reconcile。
主键是 (book_id, vol, section, key)，同册再写＝覆盖（监控取的就是最近一次，不会撞别的行）。
只在对账真跑完时写，0 也写；没跑就没有行，监控记「缺」。写失败只告警，不挡对账。"""
from __future__ import annotations

import json
import sys

from . import pending_items as P

SECTION, KEY, WRITER = "review", "reopen_blocked", "pending-reconcile"


def row(book_id: str, vol: str, res: dict) -> tuple:
    cells = list(res.get(P.BLOCKED_KEY) or [])
    return (book_id, vol, SECTION, KEY, "对账被拦张数（已有人答过、没写重问理由）", len(cells), "count", WRITER, None,
            json.dumps({"cells": cells[:20]}, ensure_ascii=False), 10)


def _sink_d1(r: tuple) -> None:
    from .._cv import connect                    # 连接自带 x-guji-src
    with connect() as conn:
        conn.execute("SELECT progress.put_metric(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)", r)


_sink = _sink_d1


def set_sink(fn) -> None:        # 测试用：换掉写库函数
    global _sink
    _sink = fn if fn else _sink_d1


def write(book_id: str, vol: str, res: dict) -> bool:
    try:
        _sink(row(book_id, vol, res))
        return True
    except Exception as e:  # noqa: BLE001 —— 指标是附带的，不挡对账
        print(f"⚠ 被拦张数指标没写成（{type(e).__name__}: {str(e)[:120]}）", file=sys.stderr)
        return False


def emit(book_id: str, vol: str, key: str, label: str, value, unit: str = "count", detail: dict | None = None) -> bool:
    """同一种写法写任意一个 review 指标：value 为 None＝读不到，记「缺」（value 空、value_text='缺'），不写 0。"""
    r = (book_id, vol, SECTION, key, label, value, unit, WRITER, None if value is not None else "缺",
         json.dumps(detail, ensure_ascii=False) if detail else None, 10)
    try:
        _sink(r)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 指标 {key} 没写成（{type(e).__name__}: {str(e)[:120]}）", file=sys.stderr)
        return False
