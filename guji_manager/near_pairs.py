"""形近字组登记表里的异体字对（叶子模块：只依赖 json／itertools／_cv，供 ai_hold、feedback.majority 共用，避免 ai_hold↔majority 成 import 环）。"""
from __future__ import annotations

import json
from pathlib import Path


def registry_variant_pairs(path=None) -> frozenset:
    """形近字组登记表（cv `config/near_groups/v2.json`）里所有 type=variant 组的字对 {frozenset({a, b})}：组内两两成对（type_override 已并在表里）。
    `path` 不给走 cv 读口；读不到登记表直接报错（异体拦不能无声失效）。"""
    import itertools
    if path:
        groups = json.loads(Path(path).read_text(encoding="utf-8"))["groups"].values()
        chars = [g["chars"] for g in groups if g.get("type") == "variant"]
    else:
        from ._cv import near_registry_mod
        chars = [list(g.chars) for g in near_registry_mod.load().by_type("variant")]
    out = {frozenset(p) for cs in chars for p in itertools.combinations(cs, 2)}
    if not path:
        out |= extra_variant_pairs()
    return frozenset(out)


def extra_variant_pairs() -> frozenset:
    """``config/variant_pairs_extra.json``：cv 认是异体、登记表没有 variant 组的字对（每条带出处）。"""
    try:
        cfg = json.loads((Path(__file__).parent / "config" / "variant_pairs_extra.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    return frozenset(frozenset(it["pair"]) for it in cfg.get("pairs") or [] if len(it.get("pair") or "") == 2 and it.get("source"))


def non_variant_pairs() -> frozenset:
    """``config/non_variant_pairs.json``：cv 异体关系图有边、但实为通假／异义的字对（每条带出处）；不当同义异体拦。"""
    try:
        cfg = json.loads((Path(__file__).parent / "config" / "non_variant_pairs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    return frozenset(frozenset(it["pair"]) for it in cfg.get("pairs") or [] if len(it.get("pair") or "") == 2 and it.get("source"))
