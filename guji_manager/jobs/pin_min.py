# -*- coding: utf-8 -*-
"""交单时按钉版清单抬执行方 manager 下限（2026-12-22，GM2 审 g27 排除名单）。

字形库钉版清单带 ``min_manager``（目前只有含排除名单 ``exclude`` 的清单）时，旧 manager 不认那个键，会建出没摘除的库。
旧版已发出去拦不住建库，所以交单这一侧把单子的 ``manager_min`` 抬到清单要求的版本，任务库领单闸就挡掉旧执行机。

读不到清单（交单机没有该册的数据目录、册没钉）就放过、提示一句，不挡交单。
"""
from __future__ import annotations

import sys

from .spec import version_n


def raise_for_manifest(raw: dict, man: dict | None) -> str | None:
    """``man`` 带 ``min_manager`` 且高于单子现有的 ``manager_min`` → 改单子，返回新值；否则返回 None。"""
    need = (man or {}).get("min_manager")
    if not need:
        return None
    cur = raw.get("manager_min")
    if cur and version_n(cur) >= version_n(need):
        return None
    raw["manager_min"] = need
    return need


def raise_manager_min(raw: dict, *, load=None, log=sys.stderr) -> str | None:
    """按这张单子生效的钉版清单抬 ``manager_min``。``load(book, pin) -> manifest|None`` 可替换（测试用）。"""
    book = raw.get("book") or (raw.get("bench") or {}).get("book")
    if not book:
        return None
    pin = (raw.get("book_overrides") or {}).get("glyph_pin")
    shown = pin
    try:
        if pin is None:
            from .precheck import pins_of
            pin = shown = pins_of(book)["glyph_pin"][0]
        if not isinstance(pin, int):
            return None
        man = (load or _load)(book, pin)
    except Exception as e:                       # noqa: BLE001 —— 读不到就放过，不挡交单
        print(f"⚠ 没核 g{shown} 清单有无排除名单（{type(e).__name__}）：交单机读不到册配置／数据目录", file=log)
        return None
    new = raise_for_manifest(raw, man)
    if new:
        print(f"⚠ 册 {book} 钉的 g{pin} 清单带排除名单，manager_min 抬到 {new}", file=log)
    return new


def _load(book: str, pin: int):
    from pathlib import Path
    from .._cv import core_glyph_pin_load_manifest as load_manifest
    from .._cv import workspace_root
    ws = workspace_root()
    return load_manifest(Path(ws), pin) if ws else None
