"""形近字组登记表里的异体字对（叶子模块：只依赖 json／itertools／_cv，供 ai_hold、feedback.majority 共用，避免 ai_hold↔majority 成 import 环）。"""
from __future__ import annotations

import functools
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


#: 不凭文意放的字对（GM3 12-22；**只此一处定义**，多数票 plan、写入闸 check_event、near-wenyi 挑格都从这里引）：
#: 未末 先看字组模型（字形判别，不是 AI 看图），模型分不清才按文意（用户 12-13）；刺剌 刻形分得开，只按刻形。
NOT_JUDGED_PAIRS = frozenset(frozenset(x) for x in ("未末", "刺剌"))
#: 「字组模型分不清」的凭据：待审原因 ``group_abstain``＝字组流程跑过、没有一路给出字（review.reasons Z01）。只对未末有效。
MODEL_ABSTAIN_PAIRS = frozenset({frozenset("未末")})
MODEL_ABSTAIN_REASON = "group_abstain"


def not_judged_reason(ch: str, machine: str | None, ref: str | None, cand: str = "", pending_reason: str | None = None) -> str | None:
    """文意判出 ``ch``、本格另一候选正好凑成 ``NOT_JUDGED_PAIRS`` 的一对 → 不放的原因；不涉及、或字组模型已弃权（未末）→ None。
    候选超过 3 个字且有机器首选／整理本时只认这两个（长候选是整组并集或库排序长串，不是本格争点）。"""
    if len(cand or "") > 3 and (machine or ref):
        cand = ""
    hit = [p for x in {*(cand or ""), machine, ref} - {None, "", ch} if (p := frozenset((ch, x))) in NOT_JUDGED_PAIRS]
    if not hit or (pending_reason == MODEL_ABSTAIN_REASON and all(p in MODEL_ABSTAIN_PAIRS for p in hit)):
        return None
    return "不判的字对（未末、刺剌）：先看字组模型／刻形，不凭文意放"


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


@functools.lru_cache(maxsize=4)
def _raw_groups(path: str, mtime_ns: int, size: int) -> tuple:
    """登记表各组的 ``pairs``（按文件路径、修改时间、大小缓存：写入闸逐事件核，原来每条事件整读两遍 3 MB 的表）。只读，别改里面的字典。"""
    return tuple(g.get("pairs") or {} for g in json.loads(Path(path).read_text(encoding="utf-8"))["groups"].values())


def _registry_pairs(path=None) -> tuple:
    if not path:
        from ._cv import near_registry_mod
        path = near_registry_mod.DEFAULT_PATH
    st = Path(path).stat()
    return _raw_groups(str(path), st.st_mtime_ns, st.st_size)


def same_class_pairs(path=None) -> frozenset:
    """登记表（v2.json）里 pairs[].dict.class=="same"（字典认是同一个字的异体）的字对。读不到登记表报错（拦不能无声失效）。"""
    out = set()
    for prs in _registry_pairs(path):
        for k, v in prs.items():
            if len(k) == 2 and isinstance(v, dict) and (v.get("dict") or {}).get("class") == "same":
                out.add(frozenset(k))
    return frozenset(out)


FORM_FIRST_PAIRS = frozenset(frozenset(x) for x in ("㓂寇", "𠋫候", "宫宮", "塡填", "象𧰼", "㐲伏", "㨂揀", "嵷嵸", "涅𣵀", "礡礴", "樵藮", "炎𤆌", "冈罔"))   # 后三对：字对关系表 variants.pairkind 已是 V（同义异体）而 manager 登记异体对里没有（总管 12-27 加）；侯／候 是两个字，不在此列；CV0 12-28 归类（ai-team domain/CV/CV0/异体字对归类-1228/归类.tsv）再加 十三对里的八对：㐲伏 㨂揀 嵷嵸 涅𣵀 礡礴＝同字异体（cv#3002 已进关系表）；樵藮 炎𤆌＝待定按异体从严、冈罔＝一书一议默认照刻形（GM3 12-28）；侯𠋫 12-28 去掉（关系表只有 A31 初判 V、只全唐文有 𠋫候 刻形登记；八本 AI 事件里没有一格靠这对放行，GM3 核）



_SCOPE_NAME = {"qtw": "全唐文", "sj": "史記", "sk": "殿本"}      # 登记表 scope_books 的书键 → 书名（只写书名不写书 id；ws→书名走 collect.WENYI_BOOK_NAMES）


def same_class_scope(path=None) -> dict:
    """{字对: 生效书名集合}：只收登记里 scope=="books" 的 same 对（其余 scope 对所有书生效，不在表里）。scope_books 键认不出的书保留原键（认不出＝不匹配，按拦）。"""
    out: dict = {}
    for prs in _registry_pairs(path):
        for k, v in prs.items():
            if len(k) == 2 and isinstance(v, dict) and (v.get("dict") or {}).get("class") == "same" and v.get("scope") == "books":
                out.setdefault(frozenset(k), set()).update(_SCOPE_NAME.get(b, b) for b in v.get("scope_books") or [])
    return out


def form_variant_block(ai, others, same_pairs=None, variants=None, *, norm=None, ws=None, scope=None) -> str | None:
    """闸漏洞修（GM3 12-28）：AI 放行字与整理本字／现字（``others``）只差异体写法 → 不放，留待审。gate 与 finish（写入闸 final_hold）共用这一个判断。
    命中：FORM_FIRST_PAIRS 五对（无条件拦），或登记表 dict.class=="same" 的字对（或 type=variant 的异体对）。只收紧，不放宽。
    登记表对（非五对）三道豁免（GM4 12-28）：混用字组只按文意；本书码位表已把两字归一（``norm``，别→别）；登记 scope=books 的对只对 scope 里的书生效
    （``ws`` 不在 scope 里才豁免；读不到 ``norm`` 当没归一、不知道 ``ws`` 当在 scope 内，都按拦）。"""
    if not ai:
        return None
    import importlib
    keep_existing_exempt = importlib.import_module("guji_manager.cand_gate").keep_existing_exempt      # 晚绑定免 import 环
    sp = same_pairs if same_pairs is not None else same_class_pairs()
    vp = variants if variants is not None else frozenset()
    sc = scope if scope is not None else same_class_scope()
    for x in others:
        if not x or x == ai:
            continue
        pr = frozenset((ai, x))
        if pr not in FORM_FIRST_PAIRS:
            if keep_existing_exempt(ai, x):          # 混用字组（己已巳、日曰等 wenyi.json mixed）只按文意判，登记里的 class=same 不适用
                continue
            m = getattr(norm, "map", None) or {}
            if m and (m.get(ai, ai) == m.get(x, x)):        # 本书码位表已把两字归一（全唐文等：別→别）：不是异体写法之争
                continue
            if ws and pr in sc:                              # 登记 scope=books：本书（书名认得出且）不在其内才豁免；认不出书名按拦
                _nm = importlib.import_module("guji_manager.collect").WENYI_BOOK_NAMES.get(ws)
                if _nm and _nm not in sc[pr]:
                    continue
        if pr in FORM_FIRST_PAIRS or pr in sp or pr in vp:
            return f"异体写法不走文意：AI字「{ai}」与整理本／现字「{x}」只差异体写法，按刻形留待审"
    return None
