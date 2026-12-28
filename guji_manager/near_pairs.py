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


def same_class_pairs(path=None) -> frozenset:
    """登记表（v2.json）里 pairs[].dict.class=="same"（字典认是同一个字的异体）的字对。读不到登记表报错（拦不能无声失效）。"""
    if path:
        groups = json.loads(Path(path).read_text(encoding="utf-8"))["groups"].values()
        raw = [g.get("pairs") or {} for g in groups]
    else:
        from ._cv import near_registry_mod
        p = Path(near_registry_mod.DEFAULT_PATH)
        raw = [g.get("pairs") or {} for g in json.loads(p.read_text(encoding="utf-8"))["groups"].values()]
    out = set()
    for prs in raw:
        for k, v in prs.items():
            if len(k) == 2 and isinstance(v, dict) and (v.get("dict") or {}).get("class") == "same":
                out.add(frozenset(k))
    return frozenset(out)


FORM_FIRST_PAIRS = frozenset(frozenset(x) for x in ("㓂寇", "𠋫候", "宫宮", "塡填", "象𧰼"))   # 后三对：字对关系表 variants.pairkind 已是 V（同义异体）而 manager 登记异体对里没有（总管 12-27 加）；侯／候 是两个字，不在此列；侯𠋫 12-28 去掉（关系表只有 A31 初判 V、只全唐文有 𠋫候 刻形登记；八本 AI 事件里没有一格靠这对放行，GM3 核）



def form_variant_block(ai, others, same_pairs=None, variants=None) -> str | None:
    """闸漏洞修（GM3 12-28）：AI 放行字与整理本字／现字（``others``）只差异体写法 → 不放，留待审。gate 与 finish（写入闸 final_hold）共用这一个判断。
    命中：FORM_FIRST_PAIRS 五对，或登记表 dict.class=="same" 的字对（或 type=variant 的异体对）。只收紧，不放宽。"""
    if not ai:
        return None
    sp = same_pairs if same_pairs is not None else same_class_pairs()
    vp = variants if variants is not None else frozenset()
    for x in others:
        if not x or x == ai:
            continue
        pr = frozenset((ai, x))
        if pr not in FORM_FIRST_PAIRS:
            import importlib
            keep_existing_exempt = importlib.import_module("guji_manager.cand_gate").keep_existing_exempt      # 晚绑定免 import 环；混用字组（己已巳、日曰等 wenyi.json mixed）只按文意判，登记里的 class=same 不适用（已巳 在表里也是 same）
            if keep_existing_exempt(ai, x):
                continue
        if pr in FORM_FIRST_PAIRS or pr in sp or pr in vp:
            return f"异体写法不走文意：AI字「{ai}」与整理本／现字「{x}」只差异体写法，按刻形留待审"
    return None
