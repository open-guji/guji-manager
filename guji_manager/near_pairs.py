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


def released_pairs() -> frozenset:
    """意思不同、不当同义异体拦的字对：cv ``config/dicts/variant_released_pairs.tsv``（CV0 12-25，逐对带依据）。
    与 ``non_variant_pairs`` 不同：这里的字不受「机器首选须同字」约束。表外的图上字对照旧拦；读不到＝空（偏严）。"""
    try:
        from . import _cv
        path = Path(_cv.near_registry_mod.REPO) / "config" / "dicts" / "variant_released_pairs.tsv"
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:  # noqa: BLE001
        return frozenset()
    return frozenset(frozenset(c) for c in (ln.split("\t")[0] for ln in lines if ln and not ln.startswith("#")) if len(c) == 2)


def non_variant_pairs() -> frozenset:
    """通假／异义字对（cv 异体关系图有边、但不是同义异体）：优先读 cv ``config/dicts/non_variant_pairs.json``（cv v0.12.32 起，与 cv 共用一份），
    读不到再用本仓 ``config/non_variant_pairs.json``（每对写出处）；两份都读不到＝空（registered_variant 因此偏严，当同义异体拦）。
    文件格式：``{"pairs": [{"pair": "解懈", "source": ...}, ...]}``。混用字组（cv wenyi.json mixed，如己已巳）不在此表。"""
    paths = []
    try:
        from . import _cv
        paths.append(Path(_cv.near_registry_mod.REPO) / "config" / "dicts" / "non_variant_pairs.json")
    except Exception:  # noqa: BLE001
        pass
    paths.append(Path(__file__).parent / "config" / "non_variant_pairs.json")
    for pth in paths:
        try:
            cfg = json.loads(pth.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out = frozenset(frozenset(it["pair"]) for it in cfg.get("pairs") or [] if len(it.get("pair") or "") == 2)
        out = frozenset(p for p in out if not _mixed(p))          # 混用字组（己已巳等）只按文意，不是通假／异义：共用文件里万一带了也剔掉
        if out:
            return out
    return frozenset()


def non_variant_chars() -> frozenset:
    """通假／异义表里出现过的所有字。"""
    return frozenset(c for pr in non_variant_pairs() for c in pr)


def _mixed(pr) -> bool:
    try:
        import importlib   # 晚绑定：cand_gate 已经 import 本模块，直接 import 会成环（test_import_cycles）
        a, b = sorted(pr)
        return bool(importlib.import_module("guji_manager.cand_gate").keep_existing_exempt(a, b))
    except Exception:  # noqa: BLE001
        return False
