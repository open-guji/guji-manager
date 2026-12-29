"""检查／闸缺输入时报「未检」，不静默当通过（GUJI-903，GM2 12-28）。

三种结果：通过、不通过、**未检（缺什么）**。未检既不算错也不算通过，单独计数、写进收尾报告：
- 会放行或落字的闸：未检＝不过（保守）；调用方用 ``blocks(res)`` 判。
- 只提示的检查：未检只计数，报告里单列「未检 N（缺什么）」。
- 「本来就不适用」（如这册本来就没有该步骤）不是未检：调用方不要调 ``note``，在代码里写明原因。

用法：``sink = Unchecked()``；缺输入处 ``sink.note("seg_check.JZFLAT", "殿本 21 p225", "没有 char_decide／seed_admit")``；
收尾 ``sink.lines()`` 给人看、``sink.summary()`` 给 SCADA／指标。进程内全局 ``GLOBAL`` 供没有传参通道的深处用。"""
from __future__ import annotations

import collections
from dataclasses import dataclass, field


@dataclass
class Unchecked:
    items: list[tuple[str, str, str]] = field(default_factory=list)       # (检查名, 对象, 缺什么)

    def note(self, check: str, what: str, missing: str) -> None:
        self.items.append((check, what, missing))

    def __len__(self) -> int:
        return len(self.items)

    def by_check(self) -> dict[str, int]:
        return dict(collections.Counter(c for c, _, _ in self.items))

    def summary(self) -> dict:
        return {"unchecked": len(self.items), "by_check": self.by_check(),
                "by_missing": dict(collections.Counter(m for _, _, m in self.items))}

    def lines(self, limit: int = 8) -> list[str]:
        if not self.items:
            return []
        out = [f"未检 {len(self.items)}（不算错也不算通过）：" + "；".join(f"{c} {n} 项" for c, n in sorted(self.by_check().items()))]
        miss = collections.Counter(m for _, _, m in self.items)
        out += [f"  缺「{m}」×{n}" for m, n in miss.most_common(limit)]
        return out

    def extend(self, other: "Unchecked") -> None:
        self.items += other.items


GLOBAL = Unchecked()


def blocks(res_or_sink) -> bool:
    """会放行／落字的闸：有未检就不放。"""
    return len(res_or_sink) > 0
