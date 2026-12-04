"""W2 合批出单（会话①做）：``Trigger`` → 一册一单 ``PlannedJob``，拼 ``guji job submit`` 参数。

口径（设计 4.1、4.2）：同册合一单，起点取最早步；静默窗口 30 分钟（最后一条事件之后没有新事件才出）；
该册有重算在跑（``ledger.busy``）就不出；一律写明 ``--pages``；铺底＝现行 main；001–060 这类出过 v0.1 的册只按页，
算出来涉及整册就停（QTW 12-03）。
"""
from __future__ import annotations

from .model import PlannedJob, Trigger

QUIET_MINUTES = 30


def group(triggers: list[Trigger], *, now=None) -> list[PlannedJob]:
    raise NotImplementedError("W2：会话①实现")


def submit_argv(job: PlannedJob) -> list[str]:
    raise NotImplementedError("W2：会话①实现")
