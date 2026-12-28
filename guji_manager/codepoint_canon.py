"""放行写入点的码位规范化（GM3 12-22，GM4 同意；collect／落文本／换包落地三处共用这一个函数，别各写一份）。

规矩（GM4 12-22）：
1. 人裁优先：level=human 的字原样返回，不归一。要改人裁走「先查用户依据→单独提交改现文、决定表不动」的人工路径。
2. 只认本书 `config/codepoints.yaml` 等的映射（单字→单字，``charnorm.CharNorm`` 已折链、去空）；表里没有的字原样返回；
   被 # 注释掉的行不在表里，自然不算。
3. 暂不归一清单（tools/dianjiao/canon_hold/暂不归一.tsv，含原因与谁放开）里的对原样返回。
4. 拆判字组（cv `registry.SHAPE_GROUPS`，如 變𠮓、候𠋫）豁免：这些对 cv 收尾也不归一。豁免判定由调用方给 ``exempt(ch, target)``，
   缺省读 cv；读不到 cv 就不豁免（只影响拆判字组，表里本无这些对时无差）。
注意：cv 收尾 `seed_admit_post` 连人裁也归一，这里不动人裁，两边差别由 CV4 与 GM4 定是否统一。
"""
from __future__ import annotations

from typing import Callable

from .charnorm import CharNorm

HUMAN_LEVELS = frozenset({"human", "reader"})


class CanonUnavailable(RuntimeError):
    """读不到 cv 的拆判字组表，无法判豁免：写入路径整批中止（GM3 12-22，CV4/协调者：没装 cv 的机器不该写文本）。"""


def _cv_shape_exempt(ch: str, target: str) -> bool:
    """拆判字组（cv `groups.registry.SHAPE_GROUPS`）里两字不同族 → 豁免（口径同 cv `steps.seed_admit_pick._shape_split`）。
    读不到 cv 就抛 ``CanonUnavailable``，不静默放行也不静默归一；只落人裁的路径不进这里（人裁与表外字在此之前就返回了）。"""
    try:
        from ._cv import SHAPE_GROUPS
    except Exception as e:  # noqa: BLE001
        raise CanonUnavailable(f"读不到 cv 的 SHAPE_GROUPS（{type(e).__name__}: {e}），无法判拆判字组豁免；"
                               "装 open-guji-cv（PYTHONPATH 或 pip install）后再写 AI 级字") from e
    return any(ch in s.members and target in s.members and not any(ch in f and target in f for f in s.flow.families)
               for s in SHAPE_GROUPS.values())


_HOLD: frozenset | None = None
_FORCE: frozenset | None = None


def _read_pairs(name: str) -> frozenset:
    from pathlib import Path
    from . import ai_hold_dir as _ahd
    f = _ahd.resolve(Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "canon_hold" / name)   # 读不到名单目录＝抛 TablesUnavailable，不当空表
    pairs = set()
    try:
        for ln in f.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and c[0] != "字" and len(c) >= 2:
                pairs.add((c[0], c[1]))
    except OSError:
        pass
    return frozenset(pairs)


def force_pairs() -> frozenset:
    """用户定过归一、不受拆判字组豁免的 (字, 规范字) 对：``tools/dianjiao/canon_hold/书码位优先于拆判豁免.tsv``。"""
    global _FORCE
    if _FORCE is None:
        _FORCE = _read_pairs("书码位优先于拆判豁免.tsv")
    return _FORCE


def hold_pairs() -> frozenset:
    """暂不归一的 (字, 规范字) 对：``tools/dianjiao/canon_hold/暂不归一.tsv``（原因、谁放开都在表里）。读不到＝空。"""
    global _HOLD
    if _HOLD is None:
        from pathlib import Path
        from . import ai_hold_dir as _ahd
        f = _ahd.resolve(Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "canon_hold" / "暂不归一.tsv")
        pairs = set()
        try:
            for ln in f.read_text(encoding="utf-8").splitlines():
                c = ln.split("\t")
                if ln.strip() and not ln.startswith("#") and c[0] != "字" and len(c) >= 2:
                    pairs.add((c[0], c[1]))
        except OSError:
            pass
        _HOLD = frozenset(pairs)
    return _HOLD


def canon_release(ch: str | None, norm: CharNorm, *, level: str | None = "ai",
                  exempt: Callable[[str, str], bool] | None = None) -> str | None:
    """放行字 ``ch`` → 写进裁定／文本的规范字。``level`` 是人裁（human／reader）则原样返回。"""
    if not ch or not norm:
        return ch
    target = norm.map.get(ch)
    if target is None or target == ch:
        return ch
    if level in HUMAN_LEVELS:
        # 人裁原样，唯一例外：用户定过「全书归一」的对（书码位优先于拆判豁免.tsv）且本书码位表列了，人裁也过（QTW／CV0 12-24：別→别）
        return target if (ch, target) in force_pairs() else ch
    if (ch, target) in hold_pairs():
        return ch
    if (ch, target) in force_pairs():
        return target
    if (exempt or _cv_shape_exempt)(ch, target):
        return ch
    return target


def lands_as(ch: str | None, norm: CharNorm, level: str | None = "human") -> str | None:
    """人裁字 ``ch`` 写进书文后会是什么字（同落字：``canon_release``）。「书文现字＝人裁字」的比较一律比这个，不比裁定原字、不用 ``same()`` 折叠
    （GM4 12-28：force_pairs 里的 別→别 人裁写进书文是「别」，拿原字比永远不结；装／裝 不在 force_pairs，不能折成同字）。"""
    return canon_release(ch, norm, level=level)


def text_matches_ruling(cur: str | None, ch: str | None, norm: CharNorm, level: str | None = "human") -> bool:
    """书文现字 ``cur`` 是否就是人裁字 ``ch`` 落下去的结果（逐字相同）。"""
    return bool(cur) and bool(ch) and cur == lands_as(ch, norm, level)
