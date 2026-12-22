"""放行写入点的码位规范化（GM3 12-22，GM4 同意；collect／落文本／换包落地三处共用这一个函数，别各写一份）。

规矩（GM4 12-22）：
1. 人裁优先：level=human 的字原样返回，不归一。要改人裁走「先查用户依据→单独提交改现文、决定表不动」的人工路径。
2. 只认本书 `config/codepoints.yaml` 等的映射（单字→单字，``charnorm.CharNorm`` 已折链、去空）；表里没有的字原样返回；
   被 # 注释掉的行不在表里，自然不算。
3. 拆判字组（cv `registry.SHAPE_GROUPS`，如 變𠮓、候𠋫）豁免：这些对 cv 收尾也不归一。豁免判定由调用方给 ``exempt(ch, target)``，
   缺省读 cv；读不到 cv 就不豁免（只影响拆判字组，表里本无这些对时无差）。
注意：cv 收尾 `seed_admit_post` 连人裁也归一，这里不动人裁，两边差别由 CV4 与 GM4 定是否统一。
"""
from __future__ import annotations

from typing import Callable

from .charnorm import CharNorm

HUMAN_LEVELS = frozenset({"human", "reader"})


def _cv_shape_exempt(ch: str, target: str) -> bool:
    try:
        from ._cv import cv_repo  # noqa: F401
        from open_guji_cv.core import registry  # type: ignore
        for g in getattr(registry, "SHAPE_GROUPS", {}).values():
            chars = g if isinstance(g, (set, frozenset, str, list, tuple)) else getattr(g, "chars", ())
            if ch in chars and target in chars:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def canon_release(ch: str | None, norm: CharNorm, *, level: str | None = "ai",
                  exempt: Callable[[str, str], bool] | None = None) -> str | None:
    """放行字 ``ch`` → 写进裁定／文本的规范字。``level`` 是人裁（human／reader）则原样返回。"""
    if not ch or level in HUMAN_LEVELS or not norm:
        return ch
    target = norm.map.get(ch)
    if target is None or target == ch:
        return ch
    if (exempt or _cv_shape_exempt)(ch, target):
        return ch
    return target
