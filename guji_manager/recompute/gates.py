"""W3 七道闸（会话②做；设计 4.3）。任何一道不过，这一册停、不标 main。

1 纯净 purity：重跑页＝要求的页；未重跑页与 main 逐字节同；cv／corpus／code 与 main 同。
2 钉子生效 pins：pins-stale 未生效＝0（``unknown`` 放行）；seg_pin_recheck 几何核过。
3 切分不回退 seg：seg gate 退 0；premain 与底包比**新增命中＝0**（重的交一张 ``roundcheck`` 单）。
4 改动范围 scope：格号或字变的列 ⊆ 钉子所在列（＋夹注顺移的同列）。
5 身份账 uid：advance 演练无 stale_shrink、无「有人裁的 u 变 gone」、@alt 别名正常。
6 作废 voids：推库 dry-run ``voids.cells`` 必须为 0；不为 0 停、同批一张卡交用户。**永不自带指纹**。
7 待审增量 pending：每页 ≤ max(5, 正文格数 5%)，每册 ≤ 30。
过闸前准备：``guji db pull --force``、删 ``cache/<册>/column_*`` 受影响页的列缓存。
"""
from __future__ import annotations

from .model import GateResult, PlannedJob

GATES = ("purity", "pins", "seg", "scope", "uid", "voids", "pending")
PENDING_PER_PAGE_MIN = 5
PENDING_PER_PAGE_FRAC = 0.05
PENDING_PER_VOL = 30


def run_all(job: PlannedJob, candidate_label: str, job_id: int) -> list[GateResult]:
    raise NotImplementedError("W3：会话②实现")


def passed(results: list[GateResult]) -> bool:
    """七道都在、都过才算过（少一道也不算过）。"""
    have = {r.name: r for r in results}
    return all(g in have and have[g].ok for g in GATES)
