"""收尾步事件的读口：`target.step` 的 `seed_admit`／`char_decide` 当同一步（CV4 P3a-1，2026-11-28）。

从 open-guji-cv `feedback/decide_events.py` 搬来（2026-12-07，拆分收尾第一批；cv 那份下个 MINOR 删）。
新旧步名不再问 cv `core.decide_names`（cv v0.9.14 前没有），改用本包 `products_io.DECIDE_STEPS`，
执行机 checkout 旧 cv（如 0.7.x）也能用；`replay_key` 仍经 `_cv` 取（旧 cv 也有）。

承诺（`ai-team domain/CV/A24/P3-接口变更通知-2026-11-28.md` 第四、六节）：

- D1 里历史事件的 `target.step=seed_admit` **永不改写**；读端永久并认两个名字；
- 「后到覆盖」按 `replay_key`（写入时间）先后重放，旧名事件与新名事件落在同一个格上互相覆盖，读时归一；
- 失效（`product_invalidate`）同时作用于两个产物目录。

本模块只做读与失效，不写事件。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..products_io import DECIDE_STEPS


def _is_decide(step: Any) -> bool:
    return step in DECIDE_STEPS


def admit_events(events: Iterable[Any], book: str | None = None, kinds: Iterable[str] | None = None,
                 unit: str | None = "cell") -> list[Any]:
    """只留收尾步名下的事件（新旧名都算），按 `replay_key` 升序。`book`／`kinds`／`unit` 给了就再筛（`unit=None` 不筛）。"""
    from .._cv import replay_key
    want = set(kinds) if kinds is not None else None
    out = []
    for e in events:
        t = e.target
        if not _is_decide(t.step):
            continue
        if unit is not None and t.unit != unit:
            continue
        if book is not None and t.book != book:
            continue
        if want is not None and e.kind not in want:
            continue
        out.append(e)
    out.sort(key=replay_key)
    return out


def decided_view(events: Iterable[Any], book: str | None = None, kinds: Iterable[str] | None = None) -> dict[str, Any]:
    """每个格 `target.key` 的**最终**收尾事件（后到覆盖；旧名与新名当同一步，谁晚谁赢）。
    注意：与 `review.verdict_view.decided_view`（`_cv.decided_view`，过绑定表的已裁字位）不是一回事。"""
    return {e.target.key: e for e in admit_events(events, book=book, kinds=kinds)}


def ruling_by_u(events: Iterable[Any], book: str | None = None, kinds: Iterable[str] | None = None) -> dict[tuple[str, int], Any]:
    """按字格永久编号 `payload.u` 查的最终裁定：`{(册, u): 事件}`，后到覆盖，新旧名同一步。
    没有整数 `u` 的事件不进表。"""
    out: dict[tuple[str, int], Any] = {}
    for e in admit_events(events, book=book, kinds=kinds):
        u = (e.payload or {}).get("u")
        if isinstance(u, int) and not isinstance(u, bool) and u > 0 and e.target.book:
            out[(e.target.book, u)] = e
    return out


def invalidate_decide(store, book: str, pk: str, reason: str, cells: list[str] | None = None) -> bool:
    """这一页的定字产物显式失效（两名目录都标，只标有条目的）；有任一名被标返回 True。
    （12-07 从 products_io 挪来，拆掉 products_io↔decide_events 的 import 环。）"""
    return bool(invalidate_final(store, book, pk, reason, cells))


def invalidate_final(store, book: str, key: str, reason: str, cells: list[str] | None = None) -> list[str]:
    """把某页收尾产物显式失效：**两个名字的目录都标**（只标存在条目的）。返回被标的步名。
    `cells` 给了只失效这些格（同 `Manifest.invalidate`）。"""
    done = []
    for step in DECIDE_STEPS:
        if store.manifest(book, step).invalidate(key, reason, cells):
            done.append(step)
    return done
