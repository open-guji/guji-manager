"""按文意判的字组（己已巳、日曰、未末……）：出人工页时跳过，分到 `llm` 层留给会话按文意裁定（仍待审、不放行）。

字表唯一真源是 cv `config/near_groups/wenyi.json`（读口 cv `manager_api.wenyi_groups()`，cv #2278，CV3 负责），本包不另抄。
旧 cv 没有这个读口时当空表：`--skip-groups` 给了也什么都不跳，行为与改前一样，并打一行提示。

`--skip-groups` 取值：`none`（缺省，不跳）／`wenyi`（登记表里全部组）／组 id 逗号列表（如 `jys,ry`，必须是登记表里的组）。
缺省关：按 doc/版本号规矩.md 开关缺省策略，缺省开会改 `layer` 的缺省输出，攒进下个 MINOR，期间由各书出页时自己给 `--skip-groups wenyi`。
"""
from __future__ import annotations

import sys

OFF = "none"
ALL = "wenyi"


def groups() -> dict[str, tuple[str, ...]]:
    """组 id → 成员字；cv 没有读口（旧版）或表读不到时返回空 dict。"""
    from .. import _cv
    try:
        return dict(_cv.wenyi_groups())
    except (ImportError, AttributeError, OSError, KeyError, ValueError):
        return {}


def resolve(spec: str | None) -> frozenset[str]:
    """`--skip-groups` 的值 → 要跳过的字集合。"""
    spec = (spec or OFF).strip()
    if spec == OFF:
        return frozenset()
    reg = groups()
    if not reg:
        print("提示：cv 没有按文意判字组登记表（cv manager_api.wenyi_groups，cv #2278 起才有），--skip-groups 不生效", file=sys.stderr)
        return frozenset()
    if spec == ALL:
        ids = list(reg)
    else:
        ids = [x.strip() for x in spec.split(",") if x.strip()]
        bad = [g for g in ids if g not in reg]
        if bad:
            raise SystemExit(f"--skip-groups 里 {bad} 不在按文意判字组登记表里（有：{sorted(reg)}）")
    return frozenset(c for g in ids for c in reg[g])


def item_chars(page_type: str, item: dict) -> set[str]:
    """一项 items 里决定它属于哪个字组的字（按页型）。"""
    if page_type == "near_pair":
        return {item.get("a") or "", item.get("b") or ""} - {""}
    if page_type == "codepoint":
        return set(item.get("chars") or ())
    return {item.get(k) or "" for k in ("ref", "ref_char", "pre")} - {""}


def drop_items(page_type: str, items: list[dict], skip: frozenset[str]) -> tuple[list[dict], int]:
    """撤掉落在按文意判字组里的项；返回 (剩下的, 撤掉几项)。`skip` 空时原样返回。"""
    if not skip:
        return items, 0
    keep = [r for r in items if not (item_chars(page_type, r) & skip)]
    return keep, len(items) - len(keep)
