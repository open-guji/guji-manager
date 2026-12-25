"""新行认旧号：改级别（或别的「同字换行」）时，新行带 ``payload.relevel_of`` 指向它替代的旧事件 id，
各消费者的记账（``feedback/consumed/<consumer>.jsonl``）里旧号已记的，新号就算已记，不再当新裁定重新消费一遍。

来由（12-22，史記）：GM4 把 138 行人裁改记成 AI，是「撤旧行、写新号」，新号在 consumed 四本账里都没有，
下一次 ``guji events route`` 会把它们当新裁定再进一次字形库、再标一次过期页（product_invalidate）。通用办法，不给某一本书手工补。

规则：
- 只在旧号**已被该消费者记账**时，才替新号记账；旧号没记的不替它记（它该怎么消费还怎么消费）；
- 账里 ``note`` 写「relevel_of 承接」，``mark_consumed`` 按事件 id 幂等，重复跑是空操作；
- ``dry_run=True`` 只数不写。
"""
from __future__ import annotations

NOTE = "relevel_of 承接"


def _old_id(e) -> str:
    return str((getattr(e, "payload", None) or {}).get("relevel_of") or "")


def pairs(events) -> list[tuple[object, str]]:
    """[(新事件, 旧号)]：只含带 ``payload.relevel_of`` 的事件。"""
    return [(e, o) for e in events if (o := _old_id(e))]


def carry(log, events=None, *, dry_run: bool = False) -> dict[str, int]:
    """把「旧号已记账」承接给新号；返回 {消费者: 新记的条数}。``events`` 缺省取全部事件。"""
    evs = list(log.iter_all()) if events is None else list(events)
    ps = pairs(evs)
    out: dict[str, int] = {}
    if not ps:
        return out
    for consumer in log.consumers():
        done = log.consumed_ids(consumer)
        todo = [e for e, o in ps if o in done and e.id not in done]
        if not todo:
            continue
        out[consumer] = len(todo) if dry_run else log.mark_consumed(consumer, todo, note=NOTE)
    return out


def carried_ids(log, events, consumer: str) -> set[str]:
    """只读版：某消费者下，哪些新事件的旧号已记账（漏消费报告里按已记账算）。"""
    done = log.consumed_ids(consumer)
    return {e.id for e, o in pairs(events) if o in done}
