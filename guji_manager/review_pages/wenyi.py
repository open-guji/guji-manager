"""按文意判的字组（己已巳、日曰、未末……）：出人工页时跳过，分到 `llm` 层留给会话按文意裁定（仍待审、不放行）。

字表唯一真源是 cv `config/near_groups/wenyi.json`（读口 cv `manager_api.wenyi_groups()`，cv #2278，CV3 负责），本包不另抄。
旧 cv 没有这个读口时当空表：`--skip-groups` 给了也什么都不跳，行为与改前一样，并打一行提示。

`--skip-groups` 取值：`wenyi`（缺省，登记表里全部组）／`none`（关，与改前逐字节一样）／组 id 逗号列表（如 `jys,ry`，必须是登记表里的组）。
缺省开（用户 11-30 定，随 v0.7.44 PATCH）；要回到旧行为给 `--skip-groups none`。

按书取（12-04，混用字组 v2，cv #2613 `wenyi_groups_for`）：给了 `book`（和 `series`，书配置里的 `series: wenyuange`）时，
只取这本书适用的组里 `human_page` 为 false 的（如文渊阁系列多出戍戌 wushu）；没给书、或 cv 早于 #2613 时照旧用全书通用的 `groups()`。

「拿不准也不出人工页」的组（cv `manager_api.wenyi_no_human_groups()`，cv #2291；现为 jys 己已巳，Sheldon 11-30「己已巳我也不会判」）
不论 `--skip-groups` 给什么都不上任何认字的人工页：`layer` 分到 `llm` 层（原因 `wenyi_no_human`），`build()` 本身撤掉这些项
（`char_review`、`cold-pages` 等直接调 `build()` 的也兜住）。格仍待审，manager 不放行；多数票定字归 cv／会话。旧 cv 没有这个读口当空集。
"""
from __future__ import annotations

import sys

OFF = "none"
ALL = "wenyi"
DEFAULT = ALL


def groups(book: str | None = None, series: str | None = None) -> dict[str, tuple[str, ...]]:
    """组 id → 成员字；cv 没有读口（旧版）或表读不到时返回空 dict。
    给了 `book`／`series` 且 cv 有 `wenyi_groups_for`（#2613 起）时按书取，只留 `human_page` 为 false 的组。"""
    from .. import _cv
    if book or series:
        try:
            got = _cv.wenyi_groups_for(book, series)
        except (ImportError, AttributeError, OSError, KeyError, ValueError, TypeError):
            got = None
        if got is not None:
            return {g: tuple(v["chars"]) for g, v in got.items() if not v.get("human_page", False)}
    try:
        return dict(_cv.wenyi_groups())
    except (ImportError, AttributeError, OSError, KeyError, ValueError):
        return {}


def no_human() -> frozenset[str]:
    """拿不准也一律不出人工页的组的字；cv 没有读口（早于 #2291）或读不到时空集。"""
    from .. import _cv
    try:
        ids = frozenset(_cv.wenyi_no_human_groups())
    except (ImportError, AttributeError, OSError, KeyError, ValueError):
        return frozenset()
    reg = groups()
    return frozenset(c for g in ids for c in reg.get(g, ()))


#: 认字的页型：按文意判字组的项从这些页里撤（切分、字块质量类页型不管字是哪个，不撤）
CHAR_PAGES = frozenset({"char_card", "char_grid", "gold_sample", "ref_check", "near_pair", "codepoint", "lib_audit"})


def resolve(spec: str | None, book: str | None = None, series: str | None = None) -> frozenset[str]:
    """`--skip-groups` 的值 → 要跳过的字集合（给了书／系列就按书取组，见 `groups`）。"""
    spec = (spec or DEFAULT).strip()
    if spec == OFF:
        return frozenset()
    reg = groups(book, series)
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
    if page_type == "lib_audit":
        return {item.get("char") or ""} - {""}
    return {item.get(k) or "" for k in ("ref", "ref_char", "pre")} - {""}


def drop_items(page_type: str, items: list[dict], skip: frozenset[str]) -> tuple[list[dict], int]:
    """撤掉落在按文意判字组里的项；返回 (剩下的, 撤掉几项)。`skip` 空时原样返回。"""
    if not skip:
        return items, 0
    keep = [r for r in items if not (item_chars(page_type, r) & skip)]
    return keep, len(items) - len(keep)
