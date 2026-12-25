"""自动重算（钉子与裁定落库后，管线自动认页、照抄 main 配方补跑、过闸、标 main）。

设计：ai-team ``domain/GM/GM2/设计-裁定落库后自动重算-2026-12-02.md``；实施方案（分块 W0–W7）：同目录
``实施方案-自动重算-2026-12-03.md``。用户 12-02 定最高到 C 级（闸全过自动标 main，作废人裁仍出卡给用户）。

三级开关 ``GUJI_RECOMPUTE_LEVEL``：``off``（缺省）／``A`` 只出单／``B`` 自动交单／``C`` 闸全过自动标 main。
**缺省关**；各书升到 cv v0.10.32 之前不在任何书上开 B／C（Book 12-03 定），上线前告 Book。

模块分工（三个会话并行，只改自己的模块和测试）：

- ``ledger``：重算账、排除名单（中心库 D1）、状态机 —— GM2 本线（W0）
- ``triggers``：按游标读事件 → (册, 页, 最早步) —— 会话①（W1）
- ``recipe``、``plan``：配方回取、交单前预检、合批出单 —— 会话①（W2）
- ``gates``：七道闸 —— 会话②（W3）
- ``loop``：定时一趟（B／C）—— GM2 本线（W6／W7）
- ``cli``：``guji recompute …`` —— GM2 本线
"""
from __future__ import annotations

import os

LEVELS = ("off", "A", "B", "C")
LEVEL_ENV = "GUJI_RECOMPUTE_LEVEL"


def level() -> str:
    """当前开关级别；没设或写错一律当 ``off``（缺省关）。"""
    v = (os.environ.get(LEVEL_ENV) or "off").strip()
    v = v.upper() if v.lower() != "off" else "off"
    return v if v in LEVELS else "off"


def at_least(want: str) -> bool:
    """当前级别是否 ≥ ``want``（``A``／``B``／``C``）。"""
    return LEVELS.index(level()) >= LEVELS.index(want)
